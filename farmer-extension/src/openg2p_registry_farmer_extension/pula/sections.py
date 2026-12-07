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


def prepare(raw, household_of):
    """Allow-listed sections with land ids assigned and the household resolved.

    `household_of(head_pula_id)` returns the household of a registered head, and
    raises ValueError when there is not exactly one.
    """
    given = raw.get("sections")
    if not isinstance(given, dict) or not given:
        raise ValueError("Pula message: sections are missing; the connector builds them")
    unknown = sorted(set(given) - ALLOWED_SECTIONS)
    if unknown:
        raise ValueError(f"Pula message: unknown sections {unknown}")
    sections = {name: [{key: value for key, value in row.items() if key not in FORBIDDEN_KEYS}
                       for row in rows] for name, rows in given.items()}

    land_ids = {}
    for land in sections.get("farmer_lands", []):
        reference = land.pop("land_ref", None)
        if not reference or reference in land_ids:
            raise ValueError("Pula land: each land needs its own land_ref")
        land_ids[reference] = land["internal_record_id"] = str(uuid4())
    for name in LAND_CHILDREN:
        for child in sections.get(name, []):
            reference = child.pop("link_land_ref", None)
            if reference not in land_ids:
                raise ValueError(f"Pula {name}: link_land_ref names no land of this farmer")
            child["link_internal_record_id"] = land_ids[reference]

    head = raw.get("head_pula_id")
    lookup = sections.get("farmer_household_lookup") or [{}]
    if head:
        if sections.get("household_information") or sections.get("hh_members"):
            raise ValueError("Pula household: a member joins its head's household and cannot enter a new one")
        lookup[0]["link_internal_record_id"] = household_of(str(head))
    sections["farmer_household_lookup"] = lookup
    return sections
