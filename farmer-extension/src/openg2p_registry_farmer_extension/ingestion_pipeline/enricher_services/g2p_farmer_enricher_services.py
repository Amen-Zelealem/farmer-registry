import logging
from copy import deepcopy
from typing import Dict
from uuid import uuid4

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...land_lookup import enrich_lands, message_id_of
from ...nidp_lookup import enrich_fayda, fayda_id_holder
from ...odk import PULA_ACTOR
from ...odk.enricher import replace_files, store_file

_logger = logging.getLogger('g2p-payload-enricher-service')

# DCI Payload Enrichers
class G2PDciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerCreateEnricherService")
        return data

class G2PDciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerUpdateEnricherService")
        return data

class G2PDciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerDeleteEnricherService")
        return data

# The farmer intake form's sections (odk/transform.py SECTIONS).
PULA_SECTIONS = frozenset({
    "farmer_household_lookup", "farmer_identity", "farmer_personal_details", "farmer_photo",
    "farmer_phones", "farmer_email", "farmer_socio_economic_health", "household_information",
    "hh_members", "farmer_location", "farmer_lands", "farmer_crops_intake",
    "farmer_farm_inputs_intake", "farmer_livestock_intake", "farmer_membership", "farmer_documents"})
PULA_LAND_CHILDREN = ("farmer_crops_intake", "farmer_farm_inputs_intake", "farmer_livestock_intake")
# Set here, never by a partner.
PULA_FORBIDDEN_KEYS = ("internal_record_id", "link_internal_record_id", "oan_documents", "matched_household_id",
                       "odk_instance_id")
# Rows one message may carry: in any section, and lands (land_lookup.MAX_LANDS).
PULA_MAX_ROWS = 100
PULA_MAX_LANDS = 20
PULA_MAX_REF = 100


def _ref(value):
    """A land_ref / link_land_ref: short non-empty text, or None."""
    return value if isinstance(value, str) and value and len(value) <= PULA_MAX_REF else None


def _pula_rows(name, rows):
    if not isinstance(rows, list):
        raise ValueError(f"Pula {name}: rows must be a list")
    limit = PULA_MAX_LANDS if name == "farmer_lands" else PULA_MAX_ROWS
    if len(rows) > limit:
        raise ValueError(f"Pula {name}: at most {limit} rows")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(key, str) for key in row):
            raise ValueError(f"Pula {name}: each row must be an object")
    return [{key: value for key, value in row.items() if key not in PULA_FORBIDDEN_KEYS} for row in rows]


def prepare_pula(raw, household_of):
    """Allow-listed sections with land ids assigned and the household resolved.

    `household_of(head_pula_id)` returns the household of a registered head, and
    raises ValueError when there is not exactly one.
    """
    if not isinstance(raw, dict):
        raise ValueError("Pula message: the payload must be an object")
    given = raw.get("sections")
    if not isinstance(given, dict) or not given:
        raise ValueError("Pula message: sections are missing; the connector builds them")
    unknown = sorted(set(given) - PULA_SECTIONS)
    if unknown:
        raise ValueError(f"Pula message: unknown sections {unknown}")
    sections = {name: _pula_rows(name, rows) for name, rows in given.items()}

    land_ids = {}
    for land in sections.get("farmer_lands", []):
        reference = _ref(land.pop("land_ref", None))
        if not reference or reference in land_ids:
            raise ValueError("Pula land: each land needs its own land_ref")
        land_ids[reference] = land["internal_record_id"] = str(uuid4())
    for name in PULA_LAND_CHILDREN:
        for child in sections.get(name, []):
            if _ref(child.pop("link_land_ref", None)) not in land_ids:
                raise ValueError(f"Pula {name}: link_land_ref names no land of this farmer")

    head = raw.get("head_pula_id")
    if head is not None and (isinstance(head, bool) or not isinstance(head, (str, int)) or len(str(head)) > PULA_MAX_REF):
        raise ValueError("Pula household: head_pula_id must be a Pula farm id")
    lookup = sections.get("farmer_household_lookup") or [{}]
    if head:
        if sections.get("household_information") or sections.get("hh_members"):
            raise ValueError("Pula household: a member joins its head's household and cannot enter a new one")
        lookup[0]["link_internal_record_id"] = household_of(str(head))
    sections["farmer_household_lookup"] = lookup
    return sections


class G2PDciPulaFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    """One Pula (Mavuno) farmer: the DCI message's reg_records[0], as a Farmer intake.

    oan-pula-integration maps Pula's payload onto this form's sections; only
    what needs the registry happens here: documents, land ids and the head's
    household. The signature is checked on arrival (odk/ingest.py).
    """

    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciPulaFarmerCreateEnricherService")
        from ...register_domain.models import G2PRegisterFarmer

        def household_of(head_pula_id):
            matches = session.execute(select(G2PRegisterFarmer).where(
                G2PRegisterFarmer.pula_id == head_pula_id,
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.is_household_head.is_(True))).scalars().all()
            if len(matches) != 1 or not matches[0].link_internal_record_id:
                raise ValueError("Household head: no single approved registered head has this Pula farm id")
            return matches[0].link_internal_record_id

        sections = prepare_pula(deepcopy(data), household_of)
        enrich_lands(sections, "PULA", message_id_of(data))
        enrich_fayda(sections, store=lambda photo: store_file(photo, session, PULA_ACTOR),
                     held_by=fayda_id_holder(session))
        # The creator is fixed: a signed partner does not choose its audit actor.
        return {"actor": PULA_ACTOR, "oan_intake_sections": replace_files(sections, session, PULA_ACTOR)}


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
