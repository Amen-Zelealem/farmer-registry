"""What an update to one section of a farmer may hold, and how its phone and land rows meet the farmer's records.
Used for Pula's updates (ingest.py) and by the generic DCI update enricher."""
from uuid import uuid4

from sqlalchemy import select

from ...common.helper import FARMER_ID_FORMAT, is_farmer_id
from .sections import CONNECTORS, INTAKE_SECTIONS, LAND_CHILDREN, partner_ref, partner_rows

# Who may send an update, and the actor its files are stored under (nidp.ingest.NIDP_ACTOR,
# nrlais.ingest.NRLAIS_ACTOR). The data model matches the signed sender.
SOURCE_ACTORS = {**{source: c.actor for source, c in CONNECTORS.items()}, "NIDP": "National ID Dedup Service",
                 "NRLAIS": "NRLAIS Land Service"}
FARMER_REGISTER_ID = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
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
    if not any(partner_ref(str(raw.get(key) or "")) for key in (
            "functional_record_id", "pula_id", "foundational_id", "fin", "rid")):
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
    rows = [{key: value for key, value in row.items() if key != "edit_action"} for row in partner_rows(name, rows)]
    if not rows:
        raise ValueError(f"Update {name}: no rows")
    return name, rows, source


def match_child_rows(name, rows, farmer, current):
    """Rows matched to the farmer's records: `current` maps CHILD_SECTIONS' field to a record id."""
    key, out, seen = CHILD_SECTIONS[name], [], set()
    for row in rows:
        value = row.get(key)
        value = str(value) if value not in (None, "") else None
        if value is None and name == "farmer_phones":
            raise ValueError("Update farmer_phones: each phone needs its phone_number")
        if value is not None:
            if value in seen:
                raise ValueError(f"Update {name}: {key} {value} is given twice")
            seen.add(value)
        if value in current:
            out.append({**row, "internal_record_id": current[value], "edit_action": "UPDATE"})
        else:
            out.append({**row, "internal_record_id": str(uuid4()), "edit_action": "ADD",
                        "link_internal_record_id": farmer})
    return out


def prepare_registered_update(data, session):
    """prepare_update for a registered farmer named by functional_record_id, with its rows as change request rows."""
    from openg2p_registry_core.models import G2PRegisterSection

    from ...register_domain.models import G2PRegisterFarmer, G2PRegisterFarmerPhone, G2PRegisterLand

    name, rows, source = prepare_update(data)
    functional_id = data.get("functional_record_id")
    if not partner_ref(functional_id):
        # A farmer still on a form is updated by the Partner API itself (pula/ingest.py).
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
    return name, rows, source
