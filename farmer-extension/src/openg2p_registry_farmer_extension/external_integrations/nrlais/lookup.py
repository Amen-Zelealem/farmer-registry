"""The NRLAIS lookup of one land, for the Lands table's Validate and the worker's recheck."""
from dataclasses import dataclass

from . import land_data_enrichment as enrichment


@dataclass(frozen=True)
class Land:
    """A land to look up, as oan_land_enrichment_candidates lists it (nrlais/candidates.sql)."""

    internal_record_id: str
    farmer_internal_record_id: str
    land_id: str
    farmer_id: str | None
    geo_hierarchy: object


def look_up(land: Land, env=None, message_id: str | None = None) -> dict | None:
    """The land's NRLAIS values, or None when neither NRLAIS nor the land service answered.
    Used by the Lands table's Validate (nrlais/validate.py) and the worker's nrlais/recheck.py.
    Blocks: run it off the event loop."""
    sections = {
        "farmer_identity": [{"odk_farmer_id": land.farmer_id}],
        "farmer_location": [{"geo_code_hierarchy_json": land.geo_hierarchy}],
        enrichment.LANDS: [{"internal_record_id": land.internal_record_id, "land_id": land.land_id}],
    }
    # The land service takes the sources it knows; this is a staff request about any land.
    enrichment.enrich_land(sections, "ODK", message_id or f"validate:{land.internal_record_id}", env=env)
    row = sections[enrichment.LANDS][0]
    if not row.get("nrlais_status"):
        return None
    fields = {key: row[key] for key in enrichment.LAND_KEYS if key in row}
    if "land_size" in fields:
        size = float(fields["land_size"])  # the Partner API change takes a number
        fields["land_size"] = int(size) if size.is_integer() else size
    return fields
