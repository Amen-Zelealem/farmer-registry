"""Partner API ingest for NIDP_FAYDA_UPDATE: the dedup service's Fayda result for a farmer.

One signed message, once per message id, in the way nrlais_ingest.py takes NRLAIS lands:
the farmer must still have the ID that was checked and the FAN must not be another
farmer's. The Fayda status fields are written on the farmer; the profile values become
one change request per section (nidp_message.route), which AWE approves at once and keeps in
its history (awe_change_source.py, 61_partner_auto_approve.sql). The answer's
correlation id is the change request ids, comma separated ("" when nothing needed approval).

A farmer still on a draft or pending form (save_on_form) takes the result on the form instead,
as nrlais_ingest.py saves NRLAIS values there: profile and status values together, the photo
when the form has none; the form's own approval covers them. The answer is INTAKE_FORM_PREFIX
+ the form's submission id. A verified result on a draft is also marked fayda_recheck.DRAFT_REMARK:
staff may save an older page over it, so NIDP is asked again once the form is submitted.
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

from ..awe_change_source import marked, marked_source
from ..fayda_recheck import DRAFT_REMARK
from ..nidp_lookup import strip_fayda_status
from . import NIDP_DATA_MODEL
from .documents import store_document
from .worker_token import service_token
from .nidp_message import (
    CLEARED_WITH_BIRTH_DATE,
    PHOTO_FIELD,
    InvalidNidpMessage,
    compact,
    parse_result,
    payload_of,
    route,
)
from .nrlais_ingest import INTAKE_FORM_PREFIX, NrlaisIngestService, _invalid, check_size

NIDP_ACTOR = "National ID Dedup Service"
DRAFT = "DRAFT"  # g2p_intake_form_submissions.draft_status of a form not yet submitted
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
       AND s.submission_id::text <> :submission
     LIMIT 1
"""
# The farmer on a form, the one still waiting first; locked with its form until the commit.
FORM_FARMER_SQL = """
    SELECT f.*, s.approval_status AS form_approval_status, s.draft_status AS form_draft_status
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE f.internal_record_id::text = :record
     ORDER BY s.approval_status = 'PENDING' DESC
     LIMIT 1
       FOR UPDATE OF f, s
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
     WHERE table_schema = current_schema() AND table_name = :table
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
    """Write a FaydaResult on a farmer: on an approved farmer, the status at once and profile
    values as change requests; on a draft or pending form, everything on the form (save_on_form).

    The caller commits. G2PRegistryException when the farmer cannot take it now."""
    farmer = (await session.execute(text(FARMER_SQL), {"record": result.internal_record_id})).mappings().first()
    if farmer is None:
        return await save_on_form(result, session)
    await _check_ids(result, farmer, "", session)

    profile = dict(result.profile)
    if result.photo and not farmer.get(PHOTO_FIELD):
        profile[PHOTO_FIELD] = store_document(result.photo, session, NIDP_ACTOR)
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
        with marked("NIDP"):  # AWE approves it at once (awe_change_source.py)
            created = await G2PRegisterChangeRequestService.get_component().create_change_request(
                payload, source_partner_id=partner_id, created_by=NIDP_ACTOR,
                bearer_token=await service_token(), skip_awe_when_token_missing=True)
        ids.append(str(created.change_request_id))
    # After the change requests: one that is refused leaves the status as it was, so the
    # service tries again. The caller commits this with the message record.
    await _write_status(result, session)
    return ",".join(ids)

async def _check_ids(result, farmer, submission_id: str, session) -> None:
    """Refuse a result for an ID the farmer no longer has, or with a FAN another farmer holds."""
    if compact(farmer.get(result.checked_id_column)) != result.checked_id:
        raise _invalid("NIDP message: the farmer's ID changed since it was checked")
    fan = result.profile.get("foundational_id")
    if fan:
        holder = (await session.execute(text(HOLDER_SQL), {
            "value": fan, "record": result.internal_record_id, "submission": submission_id})).scalar()
        if holder:
            raise _invalid(f"NIDP message: FAN already held by {holder}")


async def save_on_form(result, session) -> str:
    """Write a FaydaResult on the draft or pending form the farmer is on, as a Fayda check on
    arrival would have (nidp_lookup.py); returns INTAKE_FORM_PREFIX + its submission id.
    Values and status go in one update, so 67_fayda_id_changed.sql leaves the status as written."""
    farmer = (await session.execute(text(FORM_FARMER_SQL), {"record": result.internal_record_id})).mappings().first()
    if farmer is None:
        raise _invalid(f"NIDP message: no active farmer {result.internal_record_id}, nor one on a form")
    if farmer["form_approval_status"] != ApprovalStatusEnum.PENDING.value:
        raise _invalid("NIDP message: this farmer's form was just decided and is not in the register yet; "
                       "send it again later" if farmer["form_approval_status"] == ApprovalStatusEnum.APPROVED.value
                       else f"NIDP message: this farmer's form is {farmer['form_approval_status']}")
    submission_id = str(farmer["submission_id"])
    await _check_ids(result, farmer, submission_id, session)

    values = {**_date_safe(result.profile), **_date_safe(result.status)}
    if result.verdict == "verified" and farmer.get("form_draft_status") == DRAFT:
        # Asked again once submitted (fayda_recheck.SUBMITTED_DUE): a page opened before this
        # message would save its older details back under the verified status.
        values["enrichment_remark"] = DRAFT_REMARK
    if result.photo and not farmer.get(PHOTO_FIELD):
        values[PHOTO_FIELD] = store_document(result.photo, session, NIDP_ACTOR)
    columns = set((await session.execute(text(COLUMNS_SQL), {"table": "g2p_intake_form_farmers"})).scalars().all())
    missing = set(values) - columns
    if missing:
        _logger.warning("NIDP message: g2p_intake_form_farmers has no column %s", ", ".join(sorted(missing)))
    sets = [f"{key} = :v_{key}" for key in sorted(values) if key in columns]
    if "birth_date" in values:
        # Worked out from the typed birth date; Fayda's replaces it.
        sets += [f"{key} = NULL" for key in CLEARED_WITH_BIRTH_DATE if key in columns]
    # Column names come from nidp_message's fields and the table itself, never from input.
    await session.execute(
        text(f"UPDATE g2p_intake_form_farmers SET {', '.join(sets)} "
             "WHERE internal_record_id::text = :record AND submission_id::text = :submission"),
        {"record": result.internal_record_id, "submission": submission_id,
         **{f"v_{key}": value for key, value in values.items() if key in columns}})
    return f"{INTAKE_FORM_PREFIX}{submission_id}"


async def _refuse_pending(record: str, section_ids: list[str], session, what: str = "NIDP message") -> None:
    """A section with a pending change request takes no other; refuse before creating any.
    Also used for Pula updates (pula_ingest.py); `what` begins the message."""
    if not section_ids:
        return
    pending = (await session.execute(
        select(G2PRegisterChangeRequest.section_id).where(
            G2PRegisterChangeRequest.internal_record_id == record,
            G2PRegisterChangeRequest.section_id.in_(section_ids),
            G2PRegisterChangeRequest.approval_status == ApprovalStatusEnum.PENDING.value))).scalars().all()
    if pending:
        raise _invalid(f"{what}: change request pending for {', '.join(sorted(set(pending)))}; "
                       "send again once it is decided")

async def _write_status(result, session) -> None:
    columns = set((await session.execute(text(COLUMNS_SQL), {"table": "g2p_register_farmers"})).scalars().all())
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


def install_status_guard() -> None:
    """Take the Fayda status out of every change request not made inside marked("NIDP"): only the
    registry's NIDP code writes it (nidp_lookup.py). The dedup service's own changes (apply_result)
    keep theirs; the Celery worker's partner updates use G2PChangeRequestWorkerService, whose rows
    the enrichers have already cleaned (g2p_farmer_enricher_services._rows)."""
    original = G2PRegisterChangeRequestService.create_change_request
    guards = getattr(original, "_oan_guards", frozenset())
    if "fayda_status" in guards:
        return

    async def create_change_request(self, change_request_request_payload, *args, **kwargs):
        if marked_source() != "NIDP":
            strip_fayda_status(change_request_request_payload)
        return await original(self, change_request_request_payload, *args, **kwargs)

    create_change_request._oan_guards = guards | {"fayda_status"}
    G2PRegisterChangeRequestService.create_change_request = create_change_request


def install() -> NidpIngestService:
    """Take the NRLAIS service's place: NidpIngestService extends it (and so ODK's)."""
    install_status_guard()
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
