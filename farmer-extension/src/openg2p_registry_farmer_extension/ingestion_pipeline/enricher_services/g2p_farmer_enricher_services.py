import base64
import io
import logging
from copy import deepcopy
from typing import Dict
from uuid import uuid4

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import PULA_ACTOR
from ...land_lookup import enrich_lands, message_id_of
from ...nidp_lookup import enrich_fayda, fayda_id_holder

_logger = logging.getLogger('g2p-payload-enricher-service')


def store_document(value: Dict, session: Session, created_by: str) -> str:
    """Store an inline file ({"__type": "File", "name", "type", "data": base64}) with the
    core document handler, as core stores an upload; its registry document id.

    The document row joins the enrichment's session, which owns commit and rollback.
    """
    from openg2p_registry_core.config import Settings
    from openg2p_registry_core.helpers.document import get_document_handler
    from openg2p_registry_core.helpers.file_validation import validate_file_bytes
    from openg2p_registry_core.helpers.file_validation_profiles import (
        get_upload_validation_profile,
    )
    from openg2p_registry_core.models import G2PRegistryDocument
    from openg2p_registry_core.models.enum import DocumentBucket

    try:
        content = base64.b64decode(value.get("data") or "", validate=True)
    except (ValueError, TypeError):
        raise ValueError("Intake attachment: unreadable file; resend the message with its attachment") from None
    if not content:
        raise ValueError("Intake attachment: empty file; resend the message with its attachment")
    filename = value.get("name") or "attachment"
    content_type = value.get("type") or "application/octet-stream"
    profile = get_upload_validation_profile(DocumentBucket.DOCUMENTS, Settings.get_config(strict=False))
    if profile is not None:
        content_type = validate_file_bytes(content, profile, filename=filename).mime_type
    store_id = get_document_handler().upload(data=io.BytesIO(content), length=len(content),
                                             bucket=DocumentBucket.DOCUMENTS, content_type=content_type)
    document_id = str(uuid4())
    session.add(G2PRegistryDocument(document_id=document_id, document_store_id=store_id,
                                    bucket=DocumentBucket.DOCUMENTS, source_filename=filename,
                                    created_by=created_by))
    return document_id


def store_documents(value, session: Session, created_by: str):
    """`value` with every inline file replaced by its stored document id."""
    if isinstance(value, dict):
        if value.get("__type") == "File":
            return store_document(value, session, created_by)
        return {key: store_documents(item, session, created_by) for key, item in value.items()}
    if isinstance(value, list):
        return [store_documents(item, session, created_by) for item in value]
    return value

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
        actor = CONNECTOR_ACTORS[source]
        enrich_lands(sections, source, message_id_of(data))
        enrich_fayda(sections, store=lambda photo: store_document(photo, session, actor),
                     held_by=fayda_id_holder(session))
        return {"actor": actor, "oan_intake_sections": store_documents(sections, session, actor)}

class G2PDciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerUpdateEnricherService")
        return data

class G2PDciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerDeleteEnricherService")
        return data

# Sources whose connector builds intake sections, and the actor their files are
# stored under. A source not listed is refused.
CONNECTOR_ACTORS = {"PULA": PULA_ACTOR}
# The farmer intake form's sections (odk/transform.py SECTIONS).
INTAKE_SECTIONS = frozenset({
    "farmer_household_lookup", "farmer_identity", "farmer_personal_details", "farmer_photo",
    "farmer_phones", "farmer_email", "farmer_socio_economic_health", "household_information",
    "hh_members", "farmer_location", "farmer_lands", "farmer_crops_intake",
    "farmer_farm_inputs_intake", "farmer_livestock_intake", "farmer_membership", "farmer_documents"})
LAND_CHILDREN = ("farmer_crops_intake", "farmer_farm_inputs_intake", "farmer_livestock_intake")
# Set here, never by a partner.
FORBIDDEN_KEYS = ("internal_record_id", "link_internal_record_id", "oan_documents", "matched_household_id")
# Rows one message may carry: in any section, and lands (land_lookup.MAX_LANDS).
MAX_ROWS = 100
MAX_LANDS = 20
MAX_REF = 100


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
    return [{key: value for key, value in row.items() if key not in FORBIDDEN_KEYS} for row in rows]


def prepare_sections(raw, household_of):
    """(sections, source): allow-listed sections with land ids assigned and the household resolved.

    The source is the identity row's import_source, one of CONNECTOR_ACTORS.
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
    if source not in CONNECTOR_ACTORS:
        raise ValueError(f"Intake message: import_source must be one of {sorted(CONNECTOR_ACTORS)}")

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
    return sections, source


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
