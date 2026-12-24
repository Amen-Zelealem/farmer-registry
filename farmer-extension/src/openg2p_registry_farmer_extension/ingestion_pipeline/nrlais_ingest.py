"""Partner API ingest for NRLAIS_LAND_UPDATE, one signed DCI message at a time.

Lands in the register: the message becomes one change request, which AWE approves at once and
keeps in its history (awe_change_source.py, 61_partner_auto_approve.sql). Lands on a form still
draft or awaiting approval: the values are saved on the form, whose own approval covers them.
"""
import json
import logging
import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Awaitable, Callable

from fastapi.responses import JSONResponse
from openg2p_fastapi_common.context import component_registry, get_async_session_maker
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models import (
    G2PIntakeFormSubmission,
    G2PRegisterSection,
    IncomingRawData,
    IncomingRawDataPayload,
)
from openg2p_registry_core.models.enum import ApprovalStatusEnum, ProcessStatusEnum
from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
from openg2p_registry_core.services.g2p_register_change_request_service import (
    G2PRegisterChangeRequestService,
)
from sqlalchemy import func, select, text

from ..awe_change_source import marked
from ..land_lookup import nrlais_result_trusted, strip_nrlais_result, written_by_nrlais
from ..register_domain.derived import hectares
from ..register_domain.services.intake_datetimes import datetime_value
from . import NRLAIS_DATA_MODEL
from .signed_ingest import SignedIngestService
from .form_values import InvalidFormValue, check_coded_values
from .worker_token import service_token

NRLAIS_ACTOR = "NRLAIS Land Service"
_logger = logging.getLogger("g2p-partner-service")

LAND_SECTION = "farmer_lands"
# The correlation id of a message saved on a form, in place of a change request's id.
INTAKE_FORM_PREFIX = "intake-form:"
MAX_ROWS = 50
# A whole signed envelope, serialized. A parcel shape is the only large value.
MAX_MESSAGE_BYTES = 1024 * 1024
MAX_SHAPE_BYTES = 256 * 1024
MAX_TEXT = 100


class InvalidNrlaisMessage(ValueError):
    pass


def _text(name, value):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be text of at most {MAX_TEXT} characters")
    return value


def _land_size(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be a number of at least 0")
    return value


def _timestamp(name, value):
    try:
        datetime.fromisoformat(_text(name, value).replace("Z", "+00:00"))
    except ValueError:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be an ISO 8601 date-time") from None
    return value


def _shape(name, value):
    if isinstance(value, str):
        text = value
    elif isinstance(value, dict):
        text = json.dumps(value, separators=(",", ":"))
    else:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be GeoJSON text or an object")
    if len(text.encode("utf-8")) > MAX_SHAPE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} is larger than {MAX_SHAPE_BYTES} bytes")
    try:
        shape = json.loads(text) if isinstance(value, str) else value
    except ValueError:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} is not valid JSON") from None
    if not isinstance(shape, dict):
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be a GeoJSON object")
    return value


# Each field NRLAIS may change, and its check. None clears a field.
LAND_FIELDS = {
    "land_size": _land_size,
    "unit": _text,
    "current_land_use": _text,
    "shape_type": _text,
    "shape_coordinates_json": _shape,
    "nrlais_status": _text,
    "nrlais_checked_at": _timestamp,
}
SECTIONS = {
    LAND_SECTION: ("farmer_land_tab", LAND_FIELDS),
}


def check_size(envelope: Any) -> None:
    """Refuse an envelope larger than MAX_MESSAGE_BYTES, before any other work on it."""
    try:
        size = len(json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise InvalidNrlaisMessage("NRLAIS message: the body is not JSON") from None
    if size > MAX_MESSAGE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: the body is larger than {MAX_MESSAGE_BYTES} bytes")


@dataclass(frozen=True)
class NrlaisChange:
    farmer_internal_record_id: str
    section_id: str
    tab_id: str
    rows: list[dict[str, Any]]

    @property
    def record_ids(self) -> list[str]:
        return [row["internal_record_id"] for row in self.rows]


def payload_of(envelope: Any) -> Any:
    """The change: the only record of the DCI message, search_response[0].data.reg_records[0]."""
    try:
        (response,) = envelope["body"]["message"]["search_response"]
        (record,) = response["data"]["reg_records"]
    except (KeyError, TypeError, ValueError):
        raise InvalidNrlaisMessage(
            "NRLAIS message: send one record in message.search_response[0].data.reg_records") from None
    return record


def parse_change(payload: Any) -> NrlaisChange:
    if not isinstance(payload, dict):
        raise InvalidNrlaisMessage("NRLAIS message: the DCI record must be an object")
    farmer = payload.get("farmer_internal_record_id")
    section_id = payload.get("section_id")
    rows = payload.get("rows")
    if not isinstance(farmer, str) or not farmer or len(farmer) > MAX_TEXT:
        raise InvalidNrlaisMessage("NRLAIS message: farmer_internal_record_id is required")
    if section_id not in SECTIONS:
        raise InvalidNrlaisMessage(f"NRLAIS message: section {section_id!r} is not one NRLAIS may change")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        raise InvalidNrlaisMessage(f"NRLAIS message: rows must hold 1 to {MAX_ROWS} records")
    tab_id, allowed = SECTIONS[section_id]
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise InvalidNrlaisMessage("NRLAIS message: each row must be an object")
        record_id = row.get("internal_record_id")
        if not isinstance(record_id, str) or not record_id or len(record_id) > MAX_TEXT or record_id in seen:
            raise InvalidNrlaisMessage("NRLAIS message: each row needs its own internal_record_id")
        seen.add(record_id)
        if row.get("edit_action", "UPDATE") != "UPDATE":
            raise InvalidNrlaisMessage("NRLAIS message: rows can only UPDATE existing records")
        fields = {key: value for key, value in row.items() if key not in ("internal_record_id", "edit_action")}
        extra = set(fields) - set(allowed)
        if extra:
            raise InvalidNrlaisMessage(f"NRLAIS message: fields not allowed in {section_id}: {sorted(extra)}")
        if not fields:
            raise InvalidNrlaisMessage("NRLAIS message: a row changes nothing")
        for key, value in fields.items():
            if value is not None:
                allowed[key](key, value)
        out.append({"internal_record_id": record_id, "edit_action": "UPDATE", **fields})
    return NrlaisChange(farmer, section_id, tab_id, out)


def set_land_values(land: Any, row: dict[str, Any], columns: Any) -> None:
    """One message row onto a form's land, with the hectares that follow from it."""
    for key, value in row.items():
        if key in LAND_FIELDS:
            if key == "shape_coordinates_json" and isinstance(value, str):
                value = json.loads(value)
            setattr(land, key, datetime_value(value, columns[key]))
    land.area_in_hectare = hectares(land.land_size, land.unit)


def _invalid(message: str) -> G2PRegistryException:
    return G2PRegistryException(code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1], message=message)


class NrlaisIngestService(SignedIngestService):
    async def ingest_data(self, data_model_mnemonic, ingest_data, *, register_id=None, intake_form_id=None):
        async with get_async_session_maker()() as session:
            data_model = await self._get_data_model(ingest_data, data_model_mnemonic, session)
            if data_model.data_model_id != NRLAIS_DATA_MODEL:
                return await super().ingest_data(data_model_mnemonic, ingest_data,
                                                 register_id=register_id, intake_form_id=intake_form_id)
            try:
                check_size(ingest_data)
            except InvalidNrlaisMessage as error:
                raise _invalid(str(error)) from None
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
                change_request_id = await self.save_change(change, session, source_partner_id=partner.partner_id,
                                                           created_by=NRLAIS_ACTOR)
                ingest_id = str(uuid.uuid4())
                session.add(IncomingRawData(
                    ingest_id=ingest_id, partner_id=partner.partner_id,
                    data_model_id=data_model.data_model_id, ingest_message_id=message_id,
                    ingest_correlation_id=change_request_id, receipt_date_time=datetime.now(),
                    classification_status=ProcessStatusEnum.NOT_APPLICABLE.value))
                session.add(IncomingRawDataPayload(ingest_id=ingest_id, raw_data_json=ingest_data))
                await session.commit()
                _logger.info("NRLAIS message %s from %s: %s for %d %s row(s)", message_id,
                             partner.partner_id, change_request_id, len(change.rows), change.section_id)
                return change_request_id, None
            finally:
                await session.execute(select(func.pg_advisory_unlock(*lock)))

    @staticmethod
    async def _save_on_form(change: NrlaisChange, session) -> str | None:
        """Save the change on the form its lands are waiting on, and return the form's submission id.
        None when they are active lands of the register instead: those need a change request."""
        found = (await session.execute(
            text("SELECT internal_record_id FROM g2p_register_lands WHERE internal_record_id = ANY(:ids) "
                 "AND link_internal_record_id = :farmer AND record_status = 'ACTIVE'"),
            {"ids": change.record_ids, "farmer": change.farmer_internal_record_id})).scalars().all()
        missing = sorted(set(change.record_ids) - set(found))
        if not missing:
            return None
        from ..register_domain.models import G2PIntakeFormLand

        on_forms = (
            select(G2PIntakeFormLand, G2PIntakeFormSubmission)
            .join(G2PIntakeFormSubmission, G2PIntakeFormSubmission.submission_id == G2PIntakeFormLand.submission_id)
            .where(G2PIntakeFormLand.internal_record_id.in_(change.record_ids),
                   G2PIntakeFormLand.link_internal_record_id == change.farmer_internal_record_id))
        # Locked until the commit: an approval or an edit of the form meanwhile waits for these values.
        rows = (await session.execute(on_forms.with_for_update())).all()
        pending = [land for land, form in rows if form.approval_status == ApprovalStatusEnum.PENDING.value]
        forms = {str(land.submission_id) for land in pending}
        if len(forms) == 1 and sorted(land.internal_record_id for land in pending) == sorted(change.record_ids):
            values = {row["internal_record_id"]: row for row in change.rows}
            # Approval does not check coded values again: check them as the form's save would.
            try:
                await check_coded_values("Land", list(values.values()), "NRLAIS message")
            except InvalidFormValue as error:
                raise _invalid(str(error)) from None
            for land in pending:
                set_land_values(land, values[land.internal_record_id], G2PIntakeFormLand.__table__.columns)
            return forms.pop()
        if any(form.approval_status == ApprovalStatusEnum.APPROVED.value
               and form.register_ingest_process_status != ProcessStatusEnum.PROCESSED.value for _, form in rows):
            raise _invalid("NRLAIS message: these lands were just approved and are not in the register yet; "
                           "send it again later")
        raise _invalid(f"NRLAIS message: not active lands of farmer "
                       f"{change.farmer_internal_record_id}, nor on a form awaiting approval: {missing}")

    @staticmethod
    async def save_change(change: NrlaisChange, session, *, source_partner_id: str, created_by: str,
                          token: Callable[[], Awaitable[str | None]] = service_token,
                          requester_sub: str | None = None) -> str:
        """Save NRLAIS values for lands: on the form they are waiting on, or else as a change request
        in `created_by`'s name, its workflow started with `token`. Returns the change request's id,
        or the form's as INTAKE_FORM_PREFIX + submission id. The caller commits."""
        form = await NrlaisIngestService._save_on_form(change, session)
        if form:
            return f"{INTAKE_FORM_PREFIX}{form}"
        return await NrlaisIngestService._create_change_request(
            change, session, source_partner_id=source_partner_id, created_by=created_by,
            bearer_token=await token(), requester_sub=requester_sub)

    @staticmethod
    async def _create_change_request(change: NrlaisChange, session, *, source_partner_id: str, created_by: str,
                                     bearer_token: str | None, requester_sub: str | None) -> str:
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
        with marked("NRLAIS"):  # AWE approves it at once (awe_change_source.py)
            with written_by_nrlais():  # its NRLAIS result is kept (install_result_guard)
                created = await G2PRegisterChangeRequestService.get_component().create_change_request(
                    payload, source_partner_id=source_partner_id, created_by=created_by,
                    bearer_token=bearer_token, requester_sub=requester_sub, skip_awe_when_token_missing=True)
        return str(created.change_request_id)


def install() -> None:
    install_ingest()
    install_partner_response()
    install_result_guard()


def install_result_guard() -> None:
    """Take a land's NRLAIS result out of every change request not made inside written_by_nrlais()
    (land_lookup.py): NRLAIS's messages, Validate and a Pula update's own lookup. The Celery
    worker's partner updates use G2PChangeRequestWorkerService, whose rows the enrichers have
    already cleaned (g2p_farmer_enricher_services._rows)."""
    original = G2PRegisterChangeRequestService.create_change_request
    guards = getattr(original, "_oan_guards", frozenset())
    if "nrlais_result" in guards:
        return

    async def create_change_request(self, change_request_request_payload, *args, **kwargs):
        if not nrlais_result_trusted():
            strip_nrlais_result(change_request_request_payload)
        return await original(self, change_request_request_payload, *args, **kwargs)

    # Each guard names itself here, so installing any of them twice wraps once (nidp_ingest.py too).
    create_change_request._oan_guards = guards | {"nrlais_result"}
    G2PRegisterChangeRequestService.create_change_request = create_change_request


def install_ingest() -> NrlaisIngestService:
    """Take the ODK service's place: NrlaisIngestService extends it, so keeping both would
    leave two ODK ingest services in the registry."""
    current = G2PIngestService.get_component()
    if isinstance(current, NrlaisIngestService):
        return current
    service = NrlaisIngestService()
    component_registry.remove(service)
    if current in component_registry:
        index = component_registry.index(current)
        if isinstance(current, SignedIngestService):
            component_registry[index] = service
        else:
            component_registry.insert(index, service)
    else:
        component_registry.append(service)
    return service


def install_partner_response() -> None:
    """Serialize Partner API responses with JSON mode so datetime fields do not 500."""
    try:
        from openg2p_registry_partner_api.ingestion.helpers import request_response_helper as module
    except ImportError:
        return
    helper = module.RequestResponseHelper
    if getattr(helper, "_oan_json_mode", False):
        return
    original = helper._construct_data_model_response

    def _construct_data_model_response(self, response_template_store_id, response):
        if not response_template_store_id:
            return JSONResponse(content=response.model_dump(mode="json"))
        return original(self, response_template_store_id, response)

    helper._construct_data_model_response = _construct_data_model_response
    helper._oan_json_mode = True
