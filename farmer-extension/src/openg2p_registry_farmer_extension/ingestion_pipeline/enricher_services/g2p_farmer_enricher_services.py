import logging
from copy import deepcopy
from typing import Dict, NamedTuple
from uuid import uuid4

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import IMPORTED_RECORDS_ACTOR, IMPORTED_RECORDS_DATA_MODEL, PULA_ACTOR, PULA_DATA_MODEL
from ...common.records import store_document, store_documents
from ...common.helper import FARMER_ID_FORMAT, is_farmer_id
from ...external_integrations.nrlais.land_data_enrichment import LANDS, enrich_land, message_id_of
from ...external_integrations.nrlais.lookup import without_nrlais_result
from ...external_integrations.nidp.fayda_data_enrichment import enrich_fayda, fayda_id_holder, without_fayda_status

_logger = logging.getLogger('g2p-payload-enricher-service')


class Connector(NamedTuple):
    """A source whose connector builds the intake sections itself."""

    actor: str
    farmer_id: str | None  # field on the identity row; None: the source sends no id of its own
    data_model: str


# By import_source (compared in capitals); any other source is refused. Pula sends its
# own id for the farmer on the identity row (docs/pula-intake.md); Imported Records sends
# none, and its intakes go through the registry's usual duplicate checks
# (docs/imported-records-intake.md).
CONNECTORS = {
    "PULA": Connector(PULA_ACTOR, "pula_id", PULA_DATA_MODEL),
    "IMPORTED RECORDS": Connector(IMPORTED_RECORDS_ACTOR, None, IMPORTED_RECORDS_DATA_MODEL),
}
# The Farmer Ingestion Intake form's sections.
INTAKE_SECTIONS = frozenset({
    "farmer_household_lookup", "farmer_identity", "farmer_personal_details", "farmer_photo",
    "farmer_phones", "farmer_email", "farmer_socio_economic_health", "household_information",
    "hh_members", "farmer_location", "farmer_lands", "farmer_crops_intake",
    "farmer_farm_inputs_intake", "farmer_livestock_intake", "farmer_membership", "farmer_documents"})
LAND_CHILDREN = ("farmer_crops_intake", "farmer_farm_inputs_intake", "farmer_livestock_intake")
# Set here, never by a partner.
FORBIDDEN_KEYS = ("internal_record_id", "link_internal_record_id", "oan_documents", "matched_household_id",
                  "odk_instance_id")
# Rows one message may carry: in any section, and lands (nrlais.land_data_enrichment.MAX_LANDS).
MAX_ROWS = 100
MAX_LANDS = 20
MAX_REF = 100
# The form's limit for a source's farmer id (pula_id).
MAX_FARMER_ID = 64


def _ref(value):
    """A land_ref / link_land_ref / head_household_id: short non-empty text, or None."""
    return value if isinstance(value, str) and value and len(value) <= MAX_REF else None


def _rows(name, rows):
    if not isinstance(rows, list):
        raise ValueError(f"Intake {name}: rows must be a list")
    limit = MAX_LANDS if name == "farmer_lands" else MAX_ROWS
    if len(rows) > limit:
        raise ValueError(f"Intake {name}: at most {limit} rows")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(key, str) for key in row):
            raise ValueError(f"Intake {name}: each row must be an object")
    # Only the registry's NIDP check writes a farmer's Fayda status (nidp/fayda_data_enrichment.py), and only its
    # NRLAIS lookup a land's NRLAIS result (nrlais/lookup.py).
    rows = [without_fayda_status({key: value for key, value in row.items() if key not in FORBIDDEN_KEYS})
            for row in rows]
    return [without_nrlais_result(row) for row in rows] if name == LANDS else rows


# Who may send an update, and the actor its files are stored under (nidp.ingest.NIDP_ACTOR,
# nrlais.ingest.NRLAIS_ACTOR). The data model matches the signed sender.
SOURCE_ACTORS = {**{source: c.actor for source, c in CONNECTORS.items()}, "NIDP": "National ID Dedup Service", "NRLAIS": "NRLAIS Land Service"}
FARMER_REGISTER_ID = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
# Sections in another register an update may change, and the field that matches a row to
# one of the farmer's records.
CHILD_SECTIONS = {"farmer_phones": "phone_number", "farmer_lands": "land_id"}


def prepare_update(raw):
    """(section, rows, source) of an update: one section, its rows without fields set here.

    A registered farmer is named by functional_record_id; one still on a draft or pending
    form, which has none yet, by its Mavuno id (pula_id) or a national ID (foundational_id,
    fin, rid; ingestion_pipeline/pula_ingest.py)."""
    if not isinstance(raw, dict):
        raise ValueError("Update message: the payload must be an object")
    if not any(_ref(str(raw.get(key) or "")) for key in ("functional_record_id", "pula_id", "foundational_id",
                                                           "fin", "rid")):
        raise ValueError("Update message: functional_record_id, pula_id or a national ID names the farmer")
    source = str(raw.get("import_source") or "").upper()
    if source not in SOURCE_ACTORS:
        raise ValueError(f"Update message: import_source must be one of {sorted(SOURCE_ACTORS)}")
    given = raw.get("sections")
    if not isinstance(given, dict) or len(given) != 1:
        raise ValueError("Update message: sections holds the one section changed")
    (name, rows), = given.items()
    if name != raw.get("section"):
        raise ValueError("Update message: section names the section in sections")
    if name not in INTAKE_SECTIONS or name in LAND_CHILDREN or name in (
            "farmer_household_lookup", "household_information", "hh_members"):
        raise ValueError(f"Update {name}: not a section a partner may change")
    rows = [{key: value for key, value in row.items() if key != "edit_action"} for row in _rows(name, rows)]
    if not rows:
        raise ValueError(f"Update {name}: no rows")
    return name, rows, source


def match_child_rows(name, rows, farmer, current):
    """Rows matched to the farmer's records: `current` maps CHILD_SECTIONS' field to a record id.
    A row without that field is refused: nothing could match it again, so each update would add it
    once more."""
    key, out, seen = CHILD_SECTIONS[name], [], set()
    for row in rows:
        value = row.get(key)
        value = str(value) if value not in (None, "") else None
        if value is None:
            if name == "farmer_phones":
                raise ValueError("Update farmer_phones: each phone needs its phone_number")
            raise ValueError(f"Update {name}: each row needs its {key}")
        if value in seen:
            raise ValueError(f"Update {name}: {key} {value} is given twice")
        seen.add(value)
        if value in current:
            out.append({**row, "internal_record_id": current[value], "edit_action": "UPDATE"})
        else:
            out.append({**row, "internal_record_id": str(uuid4()), "edit_action": "ADD",
                        "link_internal_record_id": farmer})
    return out


def prepare_sections(raw, household_of):
    """(sections, source): allow-listed sections with land ids assigned and the household resolved.

    The source is the identity row's import_source, one of CONNECTORS; the row
    must carry the source's own id for the farmer when the source has one.
    `household_of(household_id, source)` returns the household when it has one
    registered head from that source, and raises ValueError otherwise.
    """
    if not isinstance(raw, dict):
        raise ValueError("Intake message: the payload must be an object")
    given = raw.get("sections")
    if not isinstance(given, dict) or not given:
        raise ValueError("Intake message: sections are missing; the connector builds them")
    unknown = sorted(set(given) - INTAKE_SECTIONS)
    if unknown:
        raise ValueError(f"Intake message: unknown sections {unknown}")
    sections = {name: _rows(name, rows) for name, rows in given.items()}

    identity = (sections.get("farmer_identity") or [{}])[0]
    source = str(identity.get("import_source") or "").upper()
    if source not in CONNECTORS:
        raise ValueError(f"Intake message: import_source must be one of {sorted(CONNECTORS)}")
    farmer_id = CONNECTORS[source].farmer_id
    value = identity.get(farmer_id) if farmer_id else None
    if farmer_id and not (isinstance(value, str) and value.strip() and len(value) <= MAX_FARMER_ID):
        raise ValueError(f"Intake identity: {farmer_id} is required, as text of at most {MAX_FARMER_ID} characters")

    land_ids = {}
    for land in sections.get("farmer_lands", []):
        reference = _ref(land.pop("land_ref", None))
        if not reference or reference in land_ids:
            raise ValueError("Intake land: each land needs its own land_ref")
        land_ids[reference] = land["internal_record_id"] = str(uuid4())
    for name in LAND_CHILDREN:
        for child in sections.get(name, []):
            if _ref(child.pop("link_land_ref", None)) not in land_ids:
                raise ValueError(f"Intake {name}: link_land_ref names no land of this farmer")

    head = raw.get("head_household_id")
    if head is not None and not _ref(head):
        raise ValueError("Intake household: head_household_id must be the head's household id")
    lookup = sections.get("farmer_household_lookup") or [{}]
    if head:
        if sections.get("household_information") or sections.get("hh_members"):
            raise ValueError("Intake household: a member joins its head's household and cannot enter a new one")
        lookup[0]["link_internal_record_id"] = household_of(head, source)
    sections["farmer_household_lookup"] = lookup
    # The photo is shown in the data migration related fields, which are not on the form an intake
    # saves to: it travels in the identity row (as odk/transform.py sends it), before the Fayda lookup,
    # which then keeps the partner's photo.
    photo = next((row.get("record_image_document_id") for row in sections.pop("farmer_photo", [])
                  if row.get("record_image_document_id")), None)
    if photo is not None:
        identity["record_image_document_id"] = photo
    # Likewise the email address: the Email section is not on the intake forms either.
    for row in sections.pop("farmer_email", []):
        for key in ("email", "emails"):
            if row.get(key) not in (None, ""):
                identity.setdefault(key, row[key])
    return sections, source


def refuse_known_farmer(session: Session, connector: Connector, farmer_id: str) -> None:
    """Refuse a new farmer whose source id the registry already has; one id at a time."""
    session.execute(select(func.pg_advisory_xact_lock(
        func.hashtext("farmer-source-id:" + connector.farmer_id), func.hashtext(farmer_id))))
    found = known_farmer(session, connector, farmer_id)
    if found:
        raise ValueError(f"Intake identity: {connector.farmer_id} {farmer_id} is already {found}; "
                         "send a change to that farmer as an update")


def known_farmer(session: Session, connector: Connector, farmer_id: str) -> str | None:
    """Where the registry has this farmer: register, open intake or pending message; else None."""
    from openg2p_registry_core.models import (
        G2PIntakeFormSubmission,
        IncomingClassifiedData,
        IncomingEnrichedTransformedData,
    )
    from openg2p_registry_core.models.enum import ApprovalStatusEnum, ProcessStatusEnum, RecordStatusEnum

    from ...register_domain.models import G2PIntakeFormFarmer, G2PRegisterFarmer

    farmer = session.execute(
        select(G2PRegisterFarmer.functional_record_id, G2PRegisterFarmer.internal_record_id)
        .where(getattr(G2PRegisterFarmer, connector.farmer_id) == farmer_id,
               G2PRegisterFarmer.record_status != RecordStatusEnum.ARCHIVED.value)
        .limit(1)).first()
    if farmer:
        return f"registered as farmer {farmer[0] or farmer[1]}"
    intake = session.execute(
        select(G2PIntakeFormSubmission.application_reference)
        .join(G2PIntakeFormFarmer, G2PIntakeFormFarmer.submission_id == G2PIntakeFormSubmission.submission_id)
        .where(getattr(G2PIntakeFormFarmer, connector.farmer_id) == farmer_id,
               G2PIntakeFormSubmission.approval_status.not_in(
                   (ApprovalStatusEnum.REJECTED.value, ApprovalStatusEnum.CANCELLED.value)),
               G2PIntakeFormSubmission.register_ingest_process_status != ProcessStatusEnum.PROCESSED.value)
        .limit(1)).first()
    if intake:
        return f"on intake {intake[0]}"
    sent_id = IncomingEnrichedTransformedData.enriched_data_json[
        ("oan_intake_sections", "farmer_identity", 0, connector.farmer_id)].as_string()
    waiting = session.execute(
        select(IncomingClassifiedData.ingest_id)
        .join(IncomingEnrichedTransformedData,
              IncomingEnrichedTransformedData.ingest_id == IncomingClassifiedData.ingest_id)
        .where(IncomingClassifiedData.data_model_id == connector.data_model,
               IncomingClassifiedData.ingestion_status.in_(
                   (ProcessStatusEnum.PENDING.value, ProcessStatusEnum.PROCESSING.value)),
               sent_id == farmer_id)
        .limit(1)).first()
    if waiting:
        return f"in message {waiting[0]}, on its way to an intake"
    return None


# DCI Payload Enrichers
class G2PDciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerCreateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        from ...register_domain.models import G2PRegisterFarmer

        def household_of(household_id, source):
            heads = session.execute(select(G2PRegisterFarmer).where(
                G2PRegisterFarmer.link_internal_record_id == household_id,
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.is_household_head.is_(True))).scalars().all()
            if len(heads) != 1 or str(heads[0].import_source or "").upper() != source:
                raise ValueError("Household head: no single approved registered head from this source "
                                 "has this household")
            return heads[0].link_internal_record_id

        sections, source = prepare_sections(deepcopy(data), household_of)
        connector = CONNECTORS[source]
        # Before any lookup or upload.
        if connector.farmer_id:
            refuse_known_farmer(session, connector, sections["farmer_identity"][0][connector.farmer_id])
        enrich_land(sections, source, message_id_of(data))
        enrich_fayda(sections, store=lambda photo: store_document(photo, session, connector.actor),
                     held_by=fayda_id_holder(session))
        return {"actor": connector.actor,
                "oan_intake_sections": store_documents(sections, session, connector.actor)}


class G2PDciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    """Every farmer update through the Partner API, whatever its source.

    A DCI person record goes on unchanged: the data model's template maps it. A record
    with "sections" changes one section of one registered farmer, named by
    functional_record_id; the pipeline has already classified it as an UPDATE of that
    section and found the farmer. The registry's own part is done here, the same for
    every source (Pula, the dedup service, NRLAIS):

    - a section of the farmer's own register takes one row, which changes the farmer;
    - a section in another register (phones, lands) takes rows matched to the farmer's
      records by CHILD_SECTIONS' field, as oan-pula-integration's direct writer matched
      them: a match is changed (UPDATE, its id), anything else is added (ADD, linked to
      the farmer). The platform's change request worker keeps only the first row, under the
      farmer's id, so Pula's updates do not come here: pula_ingest.py makes their change
      request itself, from these same rules (match_child_rows);
    - lands are checked with NRLAIS, and files are stored.

    Each becomes a change request, approved as the section's AWE policy says.
    """

    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerUpdateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        from openg2p_registry_core.models import G2PRegisterSection

        from ...register_domain.models import G2PRegisterFarmer, G2PRegisterFarmerPhone, G2PRegisterLand

        name, rows, source = prepare_update(deepcopy(data))
        functional_id = data.get("functional_record_id")
        if not _ref(functional_id):
            # A farmer still on a form is updated by the Partner API itself (pula_ingest.py).
            raise ValueError("Update message: functional_record_id names the registered farmer")
        if not is_farmer_id(functional_id):
            raise ValueError(f"Update message: {FARMER_ID_FORMAT}")
        farmers = session.execute(select(G2PRegisterFarmer.internal_record_id).where(
            G2PRegisterFarmer.functional_record_id == functional_id,
            G2PRegisterFarmer.record_status == "ACTIVE")).scalars().all()
        if len(farmers) != 1:
            raise ValueError("Farmer: no single active farmer has this functional_record_id")
        farmer = str(farmers[0])
        if name in CHILD_SECTIONS:
            model = {"farmer_phones": G2PRegisterFarmerPhone, "farmer_lands": G2PRegisterLand}[name]
            key = CHILD_SECTIONS[name]
            current = session.execute(select(model.internal_record_id, getattr(model, key)).where(
                model.link_internal_record_id == farmer,
                model.record_status != "ARCHIVED")).all()
            rows = match_child_rows(name, rows, farmer, {str(value): str(record) for record, value in current
                                                          if value not in (None, "")})
        else:
            section = session.get(G2PRegisterSection, name)
            if section is None or section.section_register_id != FARMER_REGISTER_ID:
                raise ValueError(f"Update {name}: not a section a partner may change")
            if len(rows) != 1:
                raise ValueError(f"Update {name}: one row changes the farmer")
            rows = [{**rows[0], "internal_record_id": farmer, "edit_action": "UPDATE"}]
        sections = {name: rows}
        if name == "farmer_lands":
            enrich_land(sections, source, message_id_of(data))
        actor = SOURCE_ACTORS[source]
        return {"actor": actor, "oan_intake_sections": store_documents(sections, session, actor)}


class G2PDciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerDeleteEnricherService")
        return data

# SPDCI Payload Enrichers
class G2PSpdciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerCreateEnricherService")
        return data

class G2PSpdciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerUpdateEnricherService")
        return data

class G2PSpdciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerDeleteEnricherService")
        return data

# UNDP Payload Enrichers
class G2PUndpFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerCreateEnricherService")
        return data

class G2PUndpFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerUpdateEnricherService")
        return data

class G2PUndpFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerDeleteEnricherService")
        return data
