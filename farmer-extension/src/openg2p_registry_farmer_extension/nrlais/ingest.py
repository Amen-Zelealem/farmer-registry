"""The Partner API's ingest for NRLAIS_LAND_UPDATE: one signed message, one change request.

Other data models go on to the ODK / Pula ingest (odk/ingest.py) and the platform
exactly as before. For NRLAIS:

  * the envelope must be signed by the partner's active Partner Management key
    (the same check as ODK and Pula: the model is in SIGNED_DATA_MODELS);
  * each message id is accepted once: a retry gets the first change request id back;
  * the message must pass message.py, and every land row must be an active land of
    the message's farmer;
  * the change request is created by the platform's own service, with the partner as
    its source, and its AWE workflow is started with the worker's client-credentials
    token (odk/worker_token.py), so nrlais-approver sees it.

The message is stored as an incoming record for audit, marked NOT_APPLICABLE so the
intake pipeline (classification, transformation) leaves it alone.
"""
import logging
import uuid
from datetime import datetime

from openg2p_fastapi_common.context import component_registry, get_async_session_maker
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models import G2PRegisterSection, IncomingRawData, IncomingRawDataPayload
from openg2p_registry_core.models.enum import ProcessStatusEnum
from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
from openg2p_registry_core.services.g2p_register_change_request_service import (
    G2PRegisterChangeRequestService,
)
from sqlalchemy import func, select, text

from ..odk.ingest import OdkSignedIngestService
from ..odk.worker_token import service_token
from . import NRLAIS_ACTOR, NRLAIS_DATA_MODEL
from .message import LAND_SECTION, InvalidNrlaisMessage, NrlaisChange, parse_change, payload_of

_logger = logging.getLogger("g2p-partner-service")


def _invalid(message: str) -> G2PRegistryException:
    return G2PRegistryException(code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1], message=message)


class NrlaisIngestService(OdkSignedIngestService):
    async def ingest_data(self, data_model_mnemonic, ingest_data, *, register_id=None, intake_form_id=None):
        async with get_async_session_maker()() as session:
            data_model = await self._get_data_model(ingest_data, data_model_mnemonic, session)
            if data_model.data_model_id != NRLAIS_DATA_MODEL:
                return await super().ingest_data(data_model_mnemonic, ingest_data,
                                                 register_id=register_id, intake_form_id=intake_form_id)
            partner, _, _, key_path = await self._match_model_signature_pattern(
                data_model.data_model_id, ingest_data, session)
            message_id = self._match_message_id_pattern(ingest_data, key_path)
            if not isinstance(message_id, str) or not message_id:
                raise _invalid("NRLAIS message: header.message_id is required")
            try:
                change = parse_change(payload_of(ingest_data))
            except InvalidNrlaisMessage as error:
                raise _invalid(str(error)) from None

            lock = (func.hashtext("farmer-nrlais:" + partner.partner_id), func.hashtext(message_id))
            await session.execute(select(func.pg_advisory_lock(*lock)))
            try:
                first = await self._first_ingest(session, partner.partner_id, data_model.data_model_id, message_id)
                if first is not None:
                    _logger.info("NRLAIS message %s from %s already ingested", message_id, partner.partner_id)
                    return first.ingest_correlation_id, None
                await self._check_records(change, session)
                change_request_id = await self._create_change_request(change, partner.partner_id, session)
                ingest_id = str(uuid.uuid4())
                session.add(IncomingRawData(
                    ingest_id=ingest_id, partner_id=partner.partner_id,
                    data_model_id=data_model.data_model_id, ingest_message_id=message_id,
                    ingest_correlation_id=change_request_id, receipt_date_time=datetime.now(),
                    classification_status=ProcessStatusEnum.NOT_APPLICABLE.value))
                session.add(IncomingRawDataPayload(ingest_id=ingest_id, raw_data_json=ingest_data))
                await session.commit()
                _logger.info("NRLAIS message %s from %s: change request %s for %d %s row(s)", message_id,
                             partner.partner_id, change_request_id, len(change.rows), change.section_id)
                return change_request_id, None
            finally:
                await session.execute(select(func.pg_advisory_unlock(*lock)))

    @staticmethod
    async def _check_records(change: NrlaisChange, session) -> None:
        if change.section_id != LAND_SECTION:
            return
        found = (await session.execute(
            text("SELECT internal_record_id FROM g2p_register_lands WHERE internal_record_id = ANY(:ids) "
                 "AND link_internal_record_id = :farmer AND record_status = 'ACTIVE'"),
            {"ids": change.record_ids, "farmer": change.farmer_internal_record_id})).scalars().all()
        missing = sorted(set(change.record_ids) - set(found))
        if missing:
            raise _invalid(f"NRLAIS message: not active lands of farmer "
                           f"{change.farmer_internal_record_id}: {missing}")

    @staticmethod
    async def _create_change_request(change: NrlaisChange, partner_id: str, session) -> str:
        section = (await session.execute(
            select(G2PRegisterSection).where(G2PRegisterSection.section_id == change.section_id)
        )).scalar_one_or_none()
        if section is None:
            raise _invalid(f"NRLAIS message: section {change.section_id} is not configured")
        payload = ChangeRequestRequestPayload(
            register_id=section.register_id, tab_id=change.tab_id, section_id=change.section_id,
            section_register_id=section.section_register_id,
            internal_record_id=change.farmer_internal_record_id,
            change_payload=[ChangePayload(**row) for row in change.rows])
        created = await G2PRegisterChangeRequestService.get_component().create_change_request(
            payload, source_partner_id=partner_id, created_by=NRLAIS_ACTOR,
            bearer_token=await service_token(), skip_awe_when_token_missing=True)
        return str(created.change_request_id)


def install() -> NrlaisIngestService:
    """Put the service ahead of the ODK one: the ingest controller looks it up per request."""
    current = G2PIngestService.get_component()
    if isinstance(current, NrlaisIngestService):
        return current
    service = NrlaisIngestService()
    component_registry.remove(service)
    index = component_registry.index(current) if current in component_registry else len(component_registry)
    component_registry.insert(index, service)
    return service
