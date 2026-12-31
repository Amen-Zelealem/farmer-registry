"""What an update to one section of a farmer may hold (prepare_update), and how its phone and land rows meet
the farmer's records (row_keys, match_child_rows). Used by ingest.py and the generic DCI update enricher."""
from uuid import uuid4

from sqlalchemy import select

from ...common.helper import FARMER_ID_FORMAT, is_farmer_id
from .sections import CONNECTORS, FARMER_REGISTER_ID, INTAKE_SECTIONS, LAND_CHILDREN, partner_ref, partner_rows

# Who may send an update, and the actor its files are stored under (nidp.ingest.NIDP_ACTOR,
# nrlais.ingest.NRLAIS_ACTOR). The data model matches the signed sender.
SOURCE_ACTORS = {**{source: c.actor for source, c in CONNECTORS.items()}, "NIDP": "National ID Dedup Service",
                 "NRLAIS": "NRLAIS Land Service"}
# Sections in another register an update may change, and the field matching a row to the farmer's record.
CHILD_SECTIONS = {"farmer_phones": "phone_number", "farmer_lands": "land_id"}


def prepare_update(raw):
    """(section, rows, source): the update's one section and its rows without the fields the registry sets."""
    if not isinstance(raw, dict):
        raise ValueError("Update message: the payload must be an object")
    if not any(partner_ref(str(raw.get(key) or "")) for key in ("functional_record_id", "pula_id", "foundational_id",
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
    rows = [{key: value for key, value in row.items() if key != "edit_action"} for row in partner_rows(name, rows)]
    if not rows:
        raise ValueError(f"Update {name}: no rows")
    return name, rows, source


def row_keys(name, rows):
    """Each row's CHILD_SECTIONS field, as text; refuses a row without it (nothing would find it again) or a repeat."""
    key, keys = CHILD_SECTIONS[name], []
    for row in rows:
        value = row.get(key)
        if value in (None, ""):
            if name == "farmer_phones":
                raise ValueError("Update farmer_phones: each phone needs its phone_number")
            raise ValueError(f"Update {name}: each row needs its {key}")
        value = str(value)
        if value in keys:
            raise ValueError(f"Update {name}: {key} {value} is given twice")
        keys.append(value)
    return keys


def match_child_rows(name, rows, farmer, current):
    """The rows as change request rows: UPDATE of the record `current` maps their key to, else ADD to the farmer."""
    out = []
    for row, value in zip(rows, row_keys(name, rows)):
        if value in current:
            out.append({**row, "internal_record_id": current[value], "edit_action": "UPDATE"})
        else:
            out.append({**row, "internal_record_id": str(uuid4()), "edit_action": "ADD",
                        "link_internal_record_id": farmer})
    return out


def prepare_registered_update(data, session):
    """(section, rows, source) of an update to a registered farmer named by functional_record_id, as change rows."""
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
        current = session.execute(select(model.internal_record_id, getattr(model, CHILD_SECTIONS[name])).where(
            model.link_internal_record_id == farmer,
            model.record_status != "ARCHIVED")).all()
        return name, match_child_rows(name, rows, farmer, {str(value): str(record) for record, value in current
                                                            if value not in (None, "")}), source
    section = session.get(G2PRegisterSection, name)
    if section is None or section.section_register_id != FARMER_REGISTER_ID:
        raise ValueError(f"Update {name}: not a section a partner may change")
    if len(rows) != 1:
        raise ValueError(f"Update {name}: one row changes the farmer")
    return name, [{**rows[0], "internal_record_id": farmer, "edit_action": "UPDATE"}], source
