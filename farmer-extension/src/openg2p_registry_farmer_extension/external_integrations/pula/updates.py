"""What a Pula update may change, and how its rows meet the farmer's records.

prepare_update checks an update message and cleans its rows (the enricher's _rows: no Fayda
status, no NRLAIS result); match_child_rows matches a registered farmer's phones and lands to the
rows. ingest.py uses both; so does the generic DCI update enricher
(G2PDciFarmerUpdateEnricherService), which no data model is configured to use.
"""
from uuid import uuid4

from ...ingestion_pipeline.enricher_services.g2p_farmer_enricher_services import (
    CONNECTORS,
    INTAKE_SECTIONS,
    LAND_CHILDREN,
    _ref,
    _rows,
)

# Who may send an update, and the actor its files are stored under (nidp.ingest.NIDP_ACTOR,
# nrlais.ingest.NRLAIS_ACTOR). The data model matches the signed sender.
SOURCE_ACTORS = {**{source: c.actor for source, c in CONNECTORS.items()}, "NIDP": "National ID Dedup Service", "NRLAIS": "NRLAIS Land Service"}
# Sections in another register an update may change, and the field that matches a row to
# one of the farmer's records.
CHILD_SECTIONS = {"farmer_phones": "phone_number", "farmer_lands": "land_id"}


def prepare_update(raw):
    """(section, rows, source) of an update: one section, its rows without fields set here.

    A registered farmer is named by functional_record_id; one still on a draft or pending
    form, which has none yet, by its Mavuno id (pula_id) or a national ID (foundational_id,
    fin, rid; pula/ingest.py)."""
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
