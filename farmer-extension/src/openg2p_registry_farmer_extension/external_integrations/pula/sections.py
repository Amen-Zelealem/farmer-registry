"""The intake sections a Pula or Imported Records message carries (docs/pula-intake.md): which are allowed,
and the checks on their rows before any lookup."""
from typing import NamedTuple
from uuid import uuid4

from ...ingestion_pipeline import IMPORTED_RECORDS_ACTOR, IMPORTED_RECORDS_DATA_MODEL, PULA_ACTOR, PULA_DATA_MODEL
from ..nrlais.land_data_enrichment import LANDS, MAX_LANDS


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
# Rows one message may carry in a section; lands have their own limit (MAX_LANDS).
MAX_ROWS = 100
MAX_REF = 100
# The form's limit for a source's farmer id (pula_id).
MAX_FARMER_ID = 64


def partner_ref(value):
    """A land_ref / link_land_ref / head_household_id: short non-empty text, or None."""
    return value if isinstance(value, str) and value and len(value) <= MAX_REF else None


def partner_rows(name, rows):
    """A section's rows without the fields only the registry sets; refuses too many rows, or one that is no object."""
    if not isinstance(rows, list):
        raise ValueError(f"Intake {name}: rows must be a list")
    limit = MAX_LANDS if name == LANDS else MAX_ROWS
    if len(rows) > limit:
        raise ValueError(f"Intake {name}: at most {limit} rows")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(key, str) for key in row):
            raise ValueError(f"Intake {name}: each row must be an object")
    return [{key: value for key, value in row.items() if key not in FORBIDDEN_KEYS} for row in rows]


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
    sections = {name: partner_rows(name, rows) for name, rows in given.items()}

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
        reference = partner_ref(land.pop("land_ref", None))
        if not reference or reference in land_ids:
            raise ValueError("Intake land: each land needs its own land_ref")
        land_ids[reference] = land["internal_record_id"] = str(uuid4())
    for name in LAND_CHILDREN:
        for child in sections.get(name, []):
            if partner_ref(child.pop("link_land_ref", None)) not in land_ids:
                raise ValueError(f"Intake {name}: link_land_ref names no land of this farmer")

    head = raw.get("head_household_id")
    if head is not None and not partner_ref(head):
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
