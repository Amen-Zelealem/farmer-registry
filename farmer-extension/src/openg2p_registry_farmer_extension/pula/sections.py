"""The connector's sections, made safe to save. No framework imports, so it tests alone."""
from uuid import uuid4

# The farmer intake form's sections (odk/transform.py SECTIONS).
ALLOWED_SECTIONS = frozenset({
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
    """A land_ref / link_land_ref: short non-empty text, or None."""
    return value if isinstance(value, str) and value and len(value) <= MAX_REF else None


def _rows(name, rows):
    if not isinstance(rows, list):
        raise ValueError(f"Pula {name}: rows must be a list")
    limit = MAX_LANDS if name == "farmer_lands" else MAX_ROWS
    if len(rows) > limit:
        raise ValueError(f"Pula {name}: at most {limit} rows")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(key, str) for key in row):
            raise ValueError(f"Pula {name}: each row must be an object")
    return [{key: value for key, value in row.items() if key not in FORBIDDEN_KEYS} for row in rows]


def prepare(raw, household_of):
    """Allow-listed sections with land ids assigned and the household resolved.

    `household_of(head_pula_id)` returns the household of a registered head, and
    raises ValueError when there is not exactly one.
    """
    if not isinstance(raw, dict):
        raise ValueError("Pula message: the payload must be an object")
    given = raw.get("sections")
    if not isinstance(given, dict) or not given:
        raise ValueError("Pula message: sections are missing; the connector builds them")
    unknown = sorted(set(given) - ALLOWED_SECTIONS)
    if unknown:
        raise ValueError(f"Pula message: unknown sections {unknown}")
    sections = {name: _rows(name, rows) for name, rows in given.items()}

    land_ids = {}
    for land in sections.get("farmer_lands", []):
        reference = _ref(land.pop("land_ref", None))
        if not reference or reference in land_ids:
            raise ValueError("Pula land: each land needs its own land_ref")
        land_ids[reference] = land["internal_record_id"] = str(uuid4())
    for name in LAND_CHILDREN:
        for child in sections.get(name, []):
            reference = _ref(child.pop("link_land_ref", None))
            if reference not in land_ids:
                raise ValueError(f"Pula {name}: link_land_ref names no land of this farmer")
            child["link_internal_record_id"] = land_ids[reference]

    head = raw.get("head_pula_id")
    if head is not None and (isinstance(head, bool) or not isinstance(head, (str, int)) or len(str(head)) > MAX_REF):
        raise ValueError("Pula household: head_pula_id must be a Pula farm id")
    lookup = sections.get("farmer_household_lookup") or [{}]
    if head:
        if sections.get("household_information") or sections.get("hh_members"):
            raise ValueError("Pula household: a member joins its head's household and cannot enter a new one")
        lookup[0]["link_internal_record_id"] = household_of(str(head))
    sections["farmer_household_lookup"] = lookup
    return sections
