"""Partner API ingest for NIDP_FAYDA_UPDATE: the dedup service's Fayda result for an approved farmer.

One signed message, once per message id, in the way nrlais_ingest.py takes NRLAIS lands:
the farmer must still have the ID that was checked and the FAN must not be another
farmer's. The Fayda status fields are written on the farmer; the profile values become
one change request per section (nidp_message.route), each starting approval. The answer's
correlation id is the change request ids, comma separated ("" when nothing needed approval).
"""
import logging
import uuid
from datetime import date, datetime

from openg2p_fastapi_common.context import component_registry, get_async_session_maker
from openg2p_registry_core.models import G2PRegisterChangeRequest, IncomingRawData, IncomingRawDataPayload
from openg2p_registry_core.models.enum import ApprovalStatusEnum, ProcessStatusEnum
from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
from openg2p_registry_core.services.g2p_register_change_request_service import (
    G2PRegisterChangeRequestService,
)
from sqlalchemy import func, select, text

from ..odk import NIDP_DATA_MODEL
from ..odk.enricher import store_file
from ..odk.worker_token import service_token
from .nidp_message import (
    PHOTO_FIELD,
    InvalidNidpMessage,
    compact,
    parse_result,
    payload_of,
    route,
)
from .nrlais_ingest import NrlaisIngestService, _invalid, check_size

NIDP_ACTOR = "National ID Dedup Service"
FARMER_REGISTER_ID = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
_logger = logging.getLogger("g2p-partner-service")

FARMER_SQL = """
    SELECT * FROM g2p_register_farmers
     WHERE internal_record_id = :record AND COALESCE(record_status, '') <> 'ARCHIVED'
     FOR UPDATE
"""
# As form_integrity.check_fayda_id_unique: another registered or pending farmer with this FAN.
HOLDER_SQL = """
    SELECT 'registered:' || f.internal_record_id::text
      FROM g2p_register_farmers f
     WHERE REPLACE(f.foundational_id, ' ', '') = :value AND f.internal_record_id <> :record
       AND COALESCE(f.record_status, '') <> 'ARCHIVED'
    UNION ALL
    SELECT 'pending:' || s.submission_id::text
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE REPLACE(f.foundational_id, ' ', '') = :value
       AND s.draft_status = 'FINAL' AND s.approval_status = 'PENDING'
     LIMIT 1
"""
SECTIONS_SQL = """
    SELECT s.section_id, ts.tab_id, s.section_ui_schema
      FROM g2p_register_sections s
      LEFT JOIN LATERAL (SELECT tab_id FROM g2p_register_ui_tab_sections t
                          WHERE t.section_id = s.section_id ORDER BY tab_id LIMIT 1) ts ON TRUE
     WHERE s.register_id = :register AND s.section_register_id = :register
     ORDER BY s.section_id
"""
COLUMNS_SQL = """
    SELECT column_name FROM information_schema.columns
     WHERE table_schema = current_schema() AND table_name = 'g2p_register_farmers'
"""


def _date_safe(values: dict) -> dict:
    return {key: date.fromisoformat(value) if key.endswith(("_date", "birth_date")) and isinstance(value, str)
            else value for key, value in values.items()}


class NidpIngestService(NrlaisIngestService):
    async def ingest_data(self, data_model_mnemonic, ingest_data, *, register_id=None, intake_form_id=None):
        async with get_async_session_maker()() as session:
            data_model = await self._get_data_model(ingest_data, data_model_mnemonic, session)
            if data_model.data_model_id != NIDP_DATA_MODEL:
                return await super().ingest_data(data_model_mnemonic, ingest_data,
                                                 register_id=register_id, intake_form_id=intake_form_id)
            try:
                check_size(ingest_data)
                result = parse_result(payload_of(ingest_data))
            except (InvalidNidpMessage, ValueError) as error:
                raise _invalid(str(error).replace("NRLAIS", "NIDP")) from None
            partner, _, _, key_path = await self._match_model_signature_pattern(
                data_model.data_model_id, ingest_data, session)
            message_id = self._match_message_id_pattern(ingest_data, key_path)
            if not isinstance(message_id, str) or not message_id:
                raise _invalid("NIDP message: header.message_id is required")

            lock = (func.hashtext("farmer-nidp:" + partner.partner_id), func.hashtext(message_id))
            await session.execute(select(func.pg_advisory_lock(*lock)))
            try:
                first = await self._first_ingest(session, partner.partner_id, data_model.data_model_id, message_id)
                if first is not None:
                    _logger.info("NIDP message %s from %s already ingested", message_id, partner.partner_id)
                    return first.ingest_correlation_id, None
                correlation = await apply_result(result, partner.partner_id, session)
                ingest_id = str(uuid.uuid4())
                session.add(IncomingRawData(
                    ingest_id=ingest_id, partner_id=partner.partner_id,
                    data_model_id=data_model.data_model_id, ingest_message_id=message_id,
                    ingest_correlation_id=correlation, receipt_date_time=datetime.now(),
                    classification_status=ProcessStatusEnum.NOT_APPLICABLE.value))
                session.add(IncomingRawDataPayload(ingest_id=ingest_id, raw_data_json=ingest_data))
                await session.commit()
                _logger.info("NIDP message %s from %s: farmer %s, %s, change requests [%s]", message_id,
                             partner.partner_id, result.internal_record_id, result.verdict, correlation)
                return correlation, None
            finally:
                await session.execute(select(func.pg_advisory_unlock(*lock)))

async def apply_result(result, partner_id: str | None, session) -> str:
    """Write a FaydaResult on an approved farmer: status at once, profile values as change requests.

    Used by the Partner API message and by the registry's own recheck (fayda_recheck.py). The
    caller commits. G2PRegistryException when the farmer cannot take it now."""
    farmer = (await session.execute(text(FARMER_SQL), {"record": result.internal_record_id})).mappings().first()
    if farmer is None:
        raise _invalid(f"NIDP message: no active farmer {result.internal_record_id}")
    if compact(farmer.get(result.checked_id_column)) != result.checked_id:
        raise _invalid("NIDP message: the farmer's ID changed since it was checked")
    fan = result.profile.get("foundational_id")
    if fan:
        holder = (await session.execute(
            text(HOLDER_SQL), {"value": fan, "record": result.internal_record_id})).scalar()
        if holder:
            raise _invalid(f"NIDP message: FAN already held by {holder}")

    profile = dict(result.profile)
    if result.photo and not farmer.get(PHOTO_FIELD):
        profile[PHOTO_FIELD] = store_file(result.photo, session, NIDP_ACTOR)
    sections = [(row.section_id, row.tab_id, row.section_ui_schema) for row in (await session.execute(
        text(SECTIONS_SQL), {"register": FARMER_REGISTER_ID}))]
    changes, unplaced = route(profile, sections, FARMER_REGISTER_ID, dict(farmer))
    if unplaced:
        _logger.warning("NIDP message: no section can edit %s; left out", ", ".join(unplaced))
    await _refuse_pending(result.internal_record_id, [c.section_id for c in changes], session)

    ids = []
    for change in changes:
        payload = ChangeRequestRequestPayload(
            register_id=FARMER_REGISTER_ID, tab_id=change.tab_id, section_id=change.section_id,
            section_register_id=FARMER_REGISTER_ID, internal_record_id=result.internal_record_id,
            change_payload=[ChangePayload(internal_record_id=result.internal_record_id,
                                          edit_action="UPDATE", **change.values)])
        created = await G2PRegisterChangeRequestService.get_component().create_change_request(
            payload, source_partner_id=partner_id, created_by=NIDP_ACTOR,
            bearer_token=await service_token(), skip_awe_when_token_missing=True)
        ids.append(str(created.change_request_id))
    # After the change requests: one that is refused leaves the status as it was, so the
    # service tries again. The caller commits this with the message record.
    await _write_status(result, session)
    return ",".join(ids)

async def _refuse_pending(record: str, section_ids: list[str], session) -> None:
    """A section with a pending change request takes no other; refuse before creating any."""
    if not section_ids:
        return
    pending = (await session.execute(
        select(G2PRegisterChangeRequest.section_id).where(
            G2PRegisterChangeRequest.internal_record_id == record,
            G2PRegisterChangeRequest.section_id.in_(section_ids),
            G2PRegisterChangeRequest.approval_status == ApprovalStatusEnum.PENDING.value))).scalars().all()
    if pending:
        raise _invalid(f"NIDP message: change request pending for {', '.join(sorted(set(pending)))}; "
                       "send again once it is decided")

async def _write_status(result, session) -> None:
    columns = set((await session.execute(text(COLUMNS_SQL))).scalars().all())
    values = {key: value for key, value in _date_safe(result.status).items() if key in columns}
    missing = set(result.status) - columns
    if missing:
        _logger.warning("NIDP message: g2p_register_farmers has no column %s", ", ".join(sorted(missing)))
    if not values:
        return
    # Column names come from nidp_message.STATUS_FIELDS and the table itself, never from input.
    sets = ", ".join(f"{key} = :v_{key}" for key in sorted(values))
    await session.execute(text(f"UPDATE g2p_register_farmers SET {sets} WHERE internal_record_id = :record"),
                          {"record": result.internal_record_id, **{f"v_{k}": v for k, v in values.items()}})


def install() -> NidpIngestService:
    """Take the NRLAIS service's place: NidpIngestService extends it (and so ODK's)."""
    current = G2PIngestService.get_component()
    if isinstance(current, NidpIngestService):
        return current
    service = NidpIngestService()
    component_registry.remove(service)
    if current in component_registry:
        index = component_registry.index(current)
        if isinstance(current, NrlaisIngestService):
            component_registry[index] = service
        else:
            component_registry.insert(index, service)
    else:
        component_registry.append(service)
    return service
