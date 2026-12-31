"""One land's NRLAIS lookup (Validate, recheck) and the rule that only NRLAIS code writes a land's NRLAIS result."""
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
    """The land's NRLAIS values, or None when nothing answered. Blocks: run it off the event loop."""
    sections = {
        "farmer_identity": [{"odk_farmer_id": land.farmer_id}],
        "farmer_location": [{"geo_code_hierarchy_json": land.geo_hierarchy}],
        enrichment.LANDS: [{"internal_record_id": land.internal_record_id, "land_id": land.land_id}],
    }
    # "ODK": the land service only takes sources it knows, and this is a staff request about any land.
    enrichment.enrich_land(sections, "ODK", message_id or f"validate:{land.internal_record_id}", env=env)
    row = sections[enrichment.LANDS][0]
    if not row.get("nrlais_status"):
        return None
    fields = {key: row[key] for key in enrichment.LAND_KEYS if key in row}
    if "land_size" in fields:
        size = float(fields["land_size"])  # the Partner API change takes a number
        fields["land_size"] = int(size) if size.is_integer() else size
    return fields


# Only the registry's NRLAIS code writes these; every other save drops them (derivations.keep_registry_results).
NRLAIS_RESULT = ("nrlais_status", "nrlais_checked_at", "shape_type", "shape_coordinates_json")


def without_nrlais_result(record: dict) -> dict:
    """The record without its NRLAIS result; the same dict when it has none."""
    if not any(key in record for key in NRLAIS_RESULT):
        return record
    return {key: value for key, value in record.items() if key not in NRLAIS_RESULT}


def cleared_nrlais_result(record: dict) -> dict:
    """The record with its NRLAIS result emptied."""
    return {**record, **dict.fromkeys(NRLAIS_RESULT)}


def land_id_changed(before, after) -> bool:
    """True when two Land IDs differ, ignoring surrounding spaces."""
    return str(before or "").strip() != str(after or "").strip()


async def stale_in_register(rows: list[dict], session) -> bool:
    """Empty the NRLAIS result of UPDATE rows that give a register land another Land ID; True if any changed."""
    from ...register_domain.models import G2PRegisterLand

    changed = False
    for row in rows:
        if row.get("edit_action") != "UPDATE" or "land_id" not in row or not row.get("internal_record_id"):
            continue
        land = await session.get(G2PRegisterLand, row["internal_record_id"])
        if land is None or not land_id_changed(land.land_id, row["land_id"]):
            continue
        if not land.nrlais_status and not any(row.get(key) for key in NRLAIS_RESULT):
            continue
        row.update(dict.fromkeys(NRLAIS_RESULT))
        changed = True
    return changed
