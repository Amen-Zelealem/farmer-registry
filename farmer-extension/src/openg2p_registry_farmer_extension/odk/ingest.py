"""The Partner API's ingest, with ODK signature checks and once-only events.

An ODK envelope must be signed by its partner's active Partner Management key
(signature.py). The connector retries a submission until the registry answers,
so each partner's ODK message id is accepted once: a retry gets the first
ingest's correlation id back, and a reused id with different data is refused.

Each additional farmer on a submission is ingested as a message of their own
(members.py), after the signed one is verified.
Other data models are ingested exactly as the platform does.
"""
import contextvars
import logging
from copy import deepcopy

from fastapi import HTTPException
from openg2p_fastapi_common.context import component_registry, get_async_session_maker
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.helpers.partner_management import get_partner_mgmt_settings
from openg2p_registry_core.models import IncomingRawData, IncomingRawDataPayload
from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
from sqlalchemy import func, select

from . import SIGNED_DATA_MODELS
from .members import additional_farmers, claims_to_be_additional
from .signature import InvalidOdkSignature, verify_odk_signature

_logger = logging.getLogger("g2p-partner-service")

# The verified partner match of the envelope being ingested, so the platform's
# own ingest reuses it instead of asking Partner Management and verifying again.
_matched = contextvars.ContextVar("oan_odk_matched", default=None)


class OdkSignedIngestService(G2PIngestService):
    async def ingest_data(self, data_model_mnemonic, ingest_data, *, register_id=None, intake_form_id=None):
        async with get_async_session_maker()() as session:
            data_model = await self._get_data_model(ingest_data, data_model_mnemonic, session)
            if data_model.data_model_id not in SIGNED_DATA_MODELS:
                return await super().ingest_data(data_model_mnemonic, ingest_data,
                                                 register_id=register_id, intake_form_id=intake_form_id)
            matched = await self._match_model_signature_pattern(data_model.data_model_id, ingest_data, session)
            partner, _, _, key_path = matched
            message_id = self._match_message_id_pattern(ingest_data, key_path)
            if not isinstance(message_id, str) or not message_id:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1],
                    message="ODK message: header.message_id is required; the connector sets it per submission",
                )
            if claims_to_be_additional(_message(ingest_data)):
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1],
                    message="ODK message: the instance id may not contain '#farmer-'",
                )
            token = _matched.set(matched)
            try:
                result = await self._ingest_once(session, partner.partner_id, data_model, message_id,
                                                 ingest_data, register_id, intake_form_id)
                # After the signed message, and again on a retry, so a farmer
                # left out by a failure is still ingested.
                for envelope in member_envelopes(ingest_data):
                    await self._ingest_once(session, partner.partner_id, data_model,
                                            envelope["body"]["header"]["message_id"], envelope,
                                            register_id, intake_form_id)
                return result
            finally:
                _matched.reset(token)

    async def _ingest_once(self, session, partner_id, data_model, message_id, ingest_data,
                           register_id, intake_form_id):
        lock = (func.hashtext("farmer-odk:" + partner_id), func.hashtext(message_id))
        # A session lock, held across the platform's own transaction below.
        await session.execute(select(func.pg_advisory_lock(*lock)))
        try:
            first = await self._first_ingest(session, partner_id, data_model.data_model_id, message_id)
            if first is not None:
                stored = await session.get(IncomingRawDataPayload, first.ingest_id)
                if _message(stored.raw_data_json) != _message(ingest_data):
                    raise G2PRegistryException(
                        code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1],
                        message=(f"ODK message {message_id} was already received with different data. "
                                 "The connector must send a new message id for a changed submission"),
                    )
                _logger.info("ODK message %s from %s already ingested; returning its correlation id",
                             message_id, partner_id)
                return first.ingest_correlation_id, await self._response_store_id(session, data_model)
            return await super().ingest_data(data_model.data_model_mnemonic, ingest_data,
                                             register_id=register_id, intake_form_id=intake_form_id)
        finally:
            await session.execute(select(func.pg_advisory_unlock(*lock)))

    async def _match_model_signature_pattern(self, data_model_id, ingest_data, session):
        cached = _matched.get()
        if cached is not None:
            return cached
        matched = await super()._match_model_signature_pattern(data_model_id, ingest_data, session)
        if data_model_id in SIGNED_DATA_MODELS:
            partner, signature, signature_payload, _ = matched
            try:
                await verify_odk_signature(partner.partner_id, signature, signature_payload, ingest_data,
                                           get_partner_mgmt_settings().partner_mgmt_api_url)
            except InvalidOdkSignature as error:
                raise HTTPException(status_code=401, detail=str(error)) from None
        return matched

    @staticmethod
    async def _first_ingest(session, partner_id, data_model_id, message_id):
        result = await session.execute(
            select(IncomingRawData)
            .where(IncomingRawData.partner_id == partner_id,
                   IncomingRawData.data_model_id == data_model_id,
                   IncomingRawData.ingest_message_id == message_id)
            .order_by(IncomingRawData.receipt_date_time)
            .limit(1))
        return result.scalar_one_or_none()

    @staticmethod
    async def _response_store_id(session, data_model):
        if not data_model.response_template_document_id:
            return None
        from openg2p_registry_core.services.g2p_template_service import (
            G2PTemplateService,
        )

        return await G2PTemplateService.get_component().resolve_template_store_id(
            session, data_model.response_template_document_id)


def member_envelopes(envelope) -> list[dict]:
    """One message per additional farmer of the submission in `envelope`."""
    message = _message(envelope)
    payload = message.get("payload") if isinstance(message, dict) else None
    if not isinstance(payload, dict):
        return []
    made = []
    for number, farmer in enumerate(additional_farmers(payload), 1):
        copy = deepcopy(envelope)
        copy["body"]["header"]["message_id"] += f"-farmer-{number}"
        copy["body"]["message"] = {**message, "payload": farmer}
        made.append(copy)
    return made


def _message(envelope):
    body = envelope.get("body") if isinstance(envelope, dict) else None
    return body.get("message") if isinstance(body, dict) else None


def install() -> OdkSignedIngestService:
    """Put the service ahead of core's: the ingest controller looks it up per request."""
    current = G2PIngestService.get_component()
    if isinstance(current, OdkSignedIngestService):
        return current
    service = OdkSignedIngestService()
    component_registry.remove(service)
    index = component_registry.index(current) if current in component_registry else len(component_registry)
    component_registry.insert(index, service)
    return service
