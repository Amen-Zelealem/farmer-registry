"""update_pula_information: Pula's signed update to one section of a farmer, once per message id. A registered
farmer (named by functional_record_id) gets a change request its section's policy approves (save_change_request);
a farmer on a draft or pending form, named by pula_id or a national ID, has it written on the form (save_on_form).
The rules are in docs/pula-intake.md."""
import asyncio
import logging
import uuid
from datetime import date, datetime
from typing import Any

from openg2p_fastapi_common.context import component_registry, get_async_session_maker
from openg2p_registry_core.models import (
    G2PIntakeFormSubmission,
    G2PRegisterSection,
    IncomingRawData,
    IncomingRawDataPayload,
)
from openg2p_registry_core.models.enum import ApprovalStatusEnum, ProcessStatusEnum
from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
from sqlalchemy import Date, func, select, text

from ...awe_change_source import REGISTRY_SOURCE
from ...ingestion_pipeline import PULA_ACTOR, PULA_DATA_MODEL
from ...common.helper import FARMER_ID_FORMAT, is_farmer_id
from ...common.records import check_coded_values, refuse_pending, store_documents
from ..nidp.ingest import NidpIngestService
from ...common.helper import INTAKE_FORM_PREFIX, InvalidNrlaisMessage, check_size, invalid_request, payload_of
from ...common.helper import message_of
from ...register_domain.derived import hectares
from ...register_domain.services.intake_datetimes import datetime_value
from .sections import FARMER_REGISTER_ID
from .updates import CHILD_SECTIONS, match_child_rows, prepare_update, row_keys

_logger = logging.getLogger("g2p-partner-service")

# Never set by a partner: ids, the form's own fields, and the farmer's Pula id itself.
PROTECTED = frozenset({
    "internal_record_id", "link_internal_record_id", "functional_record_id", "submission_id",
    "application_reference", "record_status", "record_name", "search_text", "created_by", "created_at",
    "last_approved_at", "last_approved_by", "pula_id", "import_source", "oan_documents",
    "matched_household_id"})


# The ids an update may name its farmer by, each matched against the same column.
LOOKUP_IDS = ("pula_id", "foundational_id", "fin", "rid")


class InvalidPulaUpdate(ValueError):
    """A Pula update refused, with the reason for the sender."""


def lookup_ids(record: dict) -> dict[str, str]:
    """The ids the update names its farmer by: pula_id as sent, national IDs without spaces or dashes."""
    out = {}
    for key in LOOKUP_IDS:
        value = record.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, (str, int)) or isinstance(value, bool) or len(str(value)) > 64:
            raise InvalidPulaUpdate(f"Pula update: {key} must be text of at most 64 characters")
        value = str(value).strip() if key == "pula_id" else "".join(str(value).split()).replace("-", "")
        if value:
            out[key] = value
    return out


def form_update(record: Any) -> bool:
    """True for a Pula update named by pula_id or a national ID, not functional_record_id: saved on a form."""
    if not (isinstance(record, dict) and "section" in record and "sections" in record
            and not record.get("functional_record_id")):
        return False
    try:
        return bool(lookup_ids(record))
    except InvalidPulaUpdate:
        return True  # refused here, with the reason


def registered_update(record: Any) -> bool:
    """A Pula update named by functional_record_id: a registered farmer's, done here as a change request."""
    return (isinstance(record, dict) and "section" in record and "sections" in record
            and bool(str(record.get("functional_record_id") or "").strip()))


def _matches(model, ids: dict[str, str]):
    """model rows any of `ids` names, each against its own column, spaces and dashes ignored."""
    from sqlalchemy import or_

    conditions = [model.pula_id == ids["pula_id"]] if "pula_id" in ids else []
    conditions += [func.regexp_replace(getattr(model, key), r"[\s-]", "", "g") == value
                   for key, value in ids.items() if key != "pula_id"]
    return or_(*conditions)


def one_farmer(found: list[tuple[str, Any]], ids: dict[str, str]) -> tuple[str, Any]:
    """The one farmer the ids name, as (kind, row); refuses none, two, or another Mavuno id."""
    named = ", ".join(f"{key} {value}" for key, value in ids.items())
    distinct = {}
    for kind, row in found:
        distinct.setdefault((kind, str(row.internal_record_id)), (kind, row))
    if not distinct:
        raise InvalidPulaUpdate(f"Pula update: no registered farmer, draft or pending form has {named}")
    if len(distinct) > 1:
        raise InvalidPulaUpdate(f"Pula update: {named} name more than one farmer; send the ids of one farmer")
    (kind, row), = distinct.values()
    sent, held = ids.get("pula_id"), (row.pula_id or "").strip()
    if sent and held and held != sent:
        raise InvalidPulaUpdate(f"Pula update: this farmer has pula_id {held}, not {sent}; a farmer's "
                                "Mavuno id is never changed")
    return kind, row


def column_values(row: dict, columns: Any) -> dict:
    """A message row as column values: refuses a PROTECTED field, drops one with no column, as the form's save does."""
    out = {}
    for key, value in row.items():
        if key in PROTECTED:
            raise InvalidPulaUpdate(f"Pula update: {key} is not set by an update")
        if key not in columns:
            _logger.warning("Pula update: the form has no field %s; dropped", key)
            continue
        column = columns[key]
        if isinstance(value, str) and isinstance(column.type, Date):
            text = value.strip()
            try:
                value = date.fromisoformat(text[:10]) if text else None
            except ValueError:
                raise InvalidPulaUpdate(f"Pula update: {key} must be a date (YYYY-MM-DD)") from None
        out[key] = datetime_value(value, column)
    return out


def match_rows(name: str, rows: list[dict], current: dict[str, Any], *,
               added: list[dict] | None = None) -> list[tuple[Any, dict]]:
    """(form row, message row) pairs by key (row_keys); an unmatched row goes to `added`, or is refused without it."""
    key = CHILD_SECTIONS[name]
    try:
        keys = row_keys(name, rows)
    except ValueError as error:
        raise InvalidPulaUpdate(str(error).replace("Update ", "Pula update ", 1)) from None
    pairs, missing = [], []
    for row, value in zip(rows, keys):
        if value in current:
            pairs.append((current[value], row))
        elif added is not None:
            added.append(row)
        else:
            missing.append(value)
    if missing:
        raise InvalidPulaUpdate(
            f"Pula update {name}: the form has no row with {key} {', '.join(missing)}; add it on the form, "
            "or send it as an update once the farmer is approved")
    return pairs


# Section -> the register whose Master Data lists its coded fields (coded_values.py).
CODED_REGISTER = {"farmer_phones": None, "farmer_lands": "Land"}


async def add_lands(rows: list[dict], form, farmer, message_id: str | None, session) -> list[tuple[Any, dict]]:
    """(form land, values) pairs for new lands on the form, linked to the farmer and looked up in NRLAIS (enrich_land)."""
    from ..nrlais.land_data_enrichment import enrich_land
    from ...register_domain.models import G2PIntakeFormLand

    lands = {"farmer_lands": [{**row, "internal_record_id": str(uuid.uuid4())} for row in rows]}
    await asyncio.to_thread(enrich_land, lands, "PULA", message_id)
    columns, now, out = G2PIntakeFormLand.__table__.columns, datetime.now(), []
    for row in lands["farmer_lands"]:
        record_id = row.pop("internal_record_id")
        land = G2PIntakeFormLand(
            internal_record_id=record_id, submission_id=form.submission_id,
            application_reference=form.application_reference, link_internal_record_id=farmer.internal_record_id,
            record_status="ACTIVE", created_by=PULA_ACTOR, created_at=now,
            last_approved_at=now, last_approved_by=PULA_ACTOR)
        session.add(land)
        out.append((land, column_values(row, columns)))
    return out


async def save_on_form(record: dict, session, message_id: str | None = None) -> str:
    """Write one Pula update on the farmer's draft or pending form; its submission id. The caller commits."""
    from ...register_domain.services.domain_validation_utils import is_blank
    from ...register_domain.models import (
        G2PIntakeFormFarmer,
        G2PIntakeFormFarmerPhone,
        G2PIntakeFormLand,
        G2PRegisterFarmer,
    )

    name, rows, source = prepare_update(record)
    if source != "PULA":
        raise InvalidPulaUpdate("Pula update: import_source must be PULA")
    ids = lookup_ids(record)
    if not ids:
        raise InvalidPulaUpdate("Pula update: pula_id or a national ID (foundational_id, fin, rid) names the farmer")

    registered = (await session.execute(
        select(G2PRegisterFarmer)
        .where(_matches(G2PRegisterFarmer, ids), G2PRegisterFarmer.record_status != "ARCHIVED"))).scalars().all()
    # Locked until the commit: an approval or a staff save of the form meanwhile waits.
    on_forms = (await session.execute(
        select(G2PIntakeFormFarmer, G2PIntakeFormSubmission)
        .join(G2PIntakeFormSubmission, G2PIntakeFormSubmission.submission_id == G2PIntakeFormFarmer.submission_id)
        .where(_matches(G2PIntakeFormFarmer, ids),
               G2PIntakeFormSubmission.approval_status.in_(
                   (ApprovalStatusEnum.PENDING.value, ApprovalStatusEnum.APPROVED.value)),
               G2PIntakeFormSubmission.register_ingest_process_status != ProcessStatusEnum.PROCESSED.value)
        .with_for_update())).all()
    forms = {str(farmer.internal_record_id): form for farmer, form in on_forms}
    kind, farmer = one_farmer([("registered", row) for row in registered]
                              + [("form", row) for row, _ in on_forms], ids)
    if kind == "registered":
        raise InvalidPulaUpdate(f"Pula update: this farmer is registered as {farmer.functional_record_id}; "
                                "name it by functional_record_id")
    form = forms[str(farmer.internal_record_id)]
    if form.approval_status != ApprovalStatusEnum.PENDING.value:
        raise InvalidPulaUpdate("Pula update: this farmer was just approved and is not in the register yet; "
                                "send it again later, by functional_record_id")
    if ids.get("pula_id") and not (farmer.pula_id or "").strip():
        farmer.pula_id = ids["pula_id"]

    section = await session.get(G2PRegisterSection, name)
    added: list[dict] = []
    if name in CHILD_SECTIONS:
        model = {"farmer_phones": G2PIntakeFormFarmerPhone, "farmer_lands": G2PIntakeFormLand}[name]
        current = (await session.execute(
            select(model).where(model.submission_id == form.submission_id,
                                model.link_internal_record_id == farmer.internal_record_id)
            .with_for_update())).scalars().all()
        key = CHILD_SECTIONS[name]
        pairs = match_rows(name, rows, {str(getattr(row, key)): row for row in current
                                        if getattr(row, key) not in (None, "")},
                           added=added if name == "farmer_lands" else None)
    elif section is not None and section.section_register_id == FARMER_REGISTER_ID:
        if len(rows) != 1:
            raise InvalidPulaUpdate(f"Pula update {name}: one row changes the farmer")
        model, pairs = G2PIntakeFormFarmer, [(farmer, rows[0])]
    else:
        raise InvalidPulaUpdate(f"Pula update {name}: not a section a partner may change")

    columns = model.__table__.columns
    planned = [(target, column_values(row, columns)) for target, row in pairs]  # all checked first
    new = [column_values(row, columns) for row in added]
    await check_coded_values(CODED_REGISTER.get(name, "Farmer"), [values for _, values in planned] + new,
                             f"Pula update {name}")
    if added:
        planned += await add_lands(added, form, farmer, message_id, session)
    for target, values in planned:
        for key, value in store_documents(values, session, PULA_ACTOR).items():
            setattr(target, key, value)
        if name == "farmer_lands" and hasattr(target, "area_in_hectare"):
            target.area_in_hectare = hectares(target.land_size, target.unit)
        if name == "farmer_lands" and "certificate_storage_id" in values and hasattr(target, "certificate_provided"):
            target.certificate_provided = not is_blank(target.certificate_storage_id)
    form.last_updated_at = datetime.now()
    return str(form.submission_id)


TAB_SQL = """
    SELECT tab_id FROM g2p_register_ui_tab_sections WHERE section_id = :section ORDER BY tab_id LIMIT 1
"""


def change_rows(name: str, rows: list[dict], farmer: str, current: dict[str, str]) -> list[dict]:
    """The change request's rows: one UPDATE of the farmer, or phones and lands by match_child_rows; refuses PROTECTED."""
    for row in rows:
        protected = sorted(PROTECTED.intersection(row))
        if protected:
            raise InvalidPulaUpdate(f"Pula update: {', '.join(protected)} is not set by an update")
    if name in CHILD_SECTIONS:
        return match_child_rows(name, rows, farmer, current)
    if len(rows) != 1:
        raise InvalidPulaUpdate(f"Pula update {name}: one row changes the farmer")
    return [{**rows[0], "internal_record_id": farmer, "edit_action": "UPDATE"}]


async def save_change_request(record: dict, session, partner_id: str, message_id: str) -> str:
    """Make one Pula update to a registered farmer a change request; its id. The caller commits."""
    from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
    from openg2p_registry_core.services.g2p_register_change_request_service import (
        G2PRegisterChangeRequestService,
    )

    from ...common.service_token import service_token
    from ..nrlais.land_data_enrichment import enrich_land
    from ...register_domain.models import G2PRegisterFarmer, G2PRegisterFarmerPhone, G2PRegisterLand

    name, rows, source = prepare_update(record)
    if source != "PULA":
        raise InvalidPulaUpdate("Pula update: import_source must be PULA")
    supplied_id = record.get("functional_record_id")
    functional_id = supplied_id.strip() if isinstance(supplied_id, str) else None
    if not is_farmer_id(functional_id):
        raise InvalidPulaUpdate(f"Pula update: {FARMER_ID_FORMAT}")
    farmers = (await session.execute(select(G2PRegisterFarmer).where(
        G2PRegisterFarmer.functional_record_id == functional_id,
        G2PRegisterFarmer.record_status == "ACTIVE"))).scalars().all()
    if len(farmers) != 1:
        raise InvalidPulaUpdate("Pula update: no single active farmer has this functional_record_id")
    farmer = farmers[0]
    sent, held = str(record.get("pula_id") or "").strip(), (farmer.pula_id or "").strip()
    if sent and held and sent != held:
        raise InvalidPulaUpdate(f"Pula update: this farmer has pula_id {held}, not {sent}; a farmer's "
                                "Mavuno id is never changed")
    farmer_id = str(farmer.internal_record_id)

    section = await session.get(G2PRegisterSection, name)
    if section is None or (name not in CHILD_SECTIONS and section.section_register_id != FARMER_REGISTER_ID):
        raise InvalidPulaUpdate(f"Pula update {name}: not a section a partner may change")
    current = {}
    if name in CHILD_SECTIONS:
        model, key = {"farmer_phones": G2PRegisterFarmerPhone, "farmer_lands": G2PRegisterLand}[name], CHILD_SECTIONS[name]
        for record_id, value in (await session.execute(select(model.internal_record_id, getattr(model, key)).where(
                model.link_internal_record_id == farmer.internal_record_id, model.record_status != "ARCHIVED"))):
            if value not in (None, ""):
                current.setdefault(str(value), str(record_id))
    try:
        rows = change_rows(name, rows, farmer_id, current)
    except ValueError as error:
        raise InvalidPulaUpdate(str(error).replace("Update ", "Pula update ", 1)) from None
    await check_coded_values(CODED_REGISTER.get(name, "Farmer"), rows, f"Pula update {name}")
    await refuse_pending(farmer_id, [section.section_id], session, "Pula update")
    tab_id = (await session.execute(text(TAB_SQL), {"section": section.section_id})).scalar()
    if not tab_id:
        raise InvalidPulaUpdate(f"Pula update {name}: the section is on no tab of the farmer")

    sections = {name: rows}
    if name == "farmer_lands":  # as a new farmer's lands are (nrlais/land_data_enrichment.py); never raises
        await asyncio.to_thread(enrich_land, sections, "PULA", message_id)
    rows = store_documents(sections, session, PULA_ACTOR)[name]
    payload = ChangeRequestRequestPayload(
        register_id=section.register_id, tab_id=tab_id, section_id=section.section_id,
        section_register_id=section.section_register_id, internal_record_id=farmer_id,
        change_payload=[ChangePayload(**row) for row in rows])
    # Not marked as NRLAIS's and NIDP's are (awe_change_source.py): the section's policy approves it.
    # Pula's own rows have no NRLAIS result (partner_rows); the one enrich_land added is kept at
    # approval, as the registry made this change request (derivations.keep_registry_results).
    created = await G2PRegisterChangeRequestService.get_component().create_change_request(
        payload, source_partner_id=partner_id, created_by=PULA_ACTOR, change_request_source=REGISTRY_SOURCE,
        bearer_token=await service_token(), skip_awe_when_token_missing=True)
    return str(created.change_request_id)


async def update_pula_information(record: dict, session, partner_id: str, message_id: str) -> str:
    """Apply one Pula update; the correlation id: the change request's id, or INTAKE_FORM_PREFIX + the form's."""
    if registered_update(record):
        return await save_change_request(record, session, partner_id, message_id)
    return f"{INTAKE_FORM_PREFIX}{await save_on_form(record, session, message_id)}"


class PulaIngestService(NidpIngestService):
    """The Partner API ingest service: Pula updates here, any other message to NIDP's (and so NRLAIS's and ODK's)."""

    async def ingest_data(self, data_model_mnemonic, ingest_data, *, register_id=None, intake_form_id=None):
        """Check, apply and record one Pula update, once per partner and message id; its correlation id."""
        async with get_async_session_maker()() as session:
            data_model = await self._get_data_model(ingest_data, data_model_mnemonic, session)
            try:
                record = payload_of(ingest_data) if data_model.data_model_id == PULA_DATA_MODEL else None
            except InvalidNrlaisMessage:
                record = None  # the pipeline reports a malformed Pula message
            registered = registered_update(record)
            if not (registered or form_update(record)):
                return await super().ingest_data(data_model_mnemonic, ingest_data,
                                                 register_id=register_id, intake_form_id=intake_form_id)
            try:
                check_size(ingest_data)
            except InvalidNrlaisMessage as error:
                raise invalid_request(str(error).replace("NRLAIS", "Pula")) from None
            partner, _, _, key_path = await self._match_model_signature_pattern(
                data_model.data_model_id, ingest_data, session)
            message_id = self._match_message_id_pattern(ingest_data, key_path)
            if not isinstance(message_id, str) or not message_id:
                raise invalid_request("Pula update: header.message_id is required")

            lock = (func.hashtext("farmer-pula-update:" + partner.partner_id), func.hashtext(message_id))
            await session.execute(select(func.pg_advisory_lock(*lock)))
            try:
                first = await self._first_ingest(session, partner.partner_id, data_model.data_model_id, message_id)
                if first is not None:
                    stored = await session.get(IncomingRawDataPayload, first.ingest_id)
                    if message_of(stored.raw_data_json) != message_of(ingest_data):
                        raise invalid_request(f"Message {message_id} was already received with different data. "
                                       "Send a changed message with a new message id")
                    _logger.info("Pula update %s from %s already ingested", message_id, partner.partner_id)
                    return first.ingest_correlation_id, await self._response_store_id(session, data_model)
                try:
                    correlation = await update_pula_information(record, session, partner.partner_id, message_id)
                except (InvalidPulaUpdate, ValueError) as error:
                    await session.rollback()
                    raise invalid_request(str(error)) from None
                ingest_id = str(uuid.uuid4())
                session.add(IncomingRawData(
                    ingest_id=ingest_id, partner_id=partner.partner_id,
                    data_model_id=data_model.data_model_id, ingest_message_id=message_id,
                    ingest_correlation_id=correlation, receipt_date_time=datetime.now(),
                    classification_status=ProcessStatusEnum.NOT_APPLICABLE.value))
                session.add(IncomingRawDataPayload(ingest_id=ingest_id, raw_data_json=ingest_data))
                await session.commit()
                _logger.info("Pula update %s from %s: %s saved as %s", message_id,
                             partner.partner_id, record.get("section"), correlation)
                return correlation, await self._response_store_id(session, data_model)
            finally:
                await session.execute(select(func.pg_advisory_unlock(*lock)))


def install() -> PulaIngestService:
    """Take the NIDP service's place: PulaIngestService extends it (and so NRLAIS's and ODK's)."""
    current = G2PIngestService.get_component()
    if isinstance(current, PulaIngestService):
        return current
    service = PulaIngestService()
    component_registry.remove(service)
    if current in component_registry:
        index = component_registry.index(current)
        if isinstance(current, NidpIngestService):
            component_registry[index] = service
        else:
            component_registry.insert(index, service)
    else:
        component_registry.append(service)
    return service
