"""Every sample farmer intake the db-seed loader builds fills every field the seeded Farmer form requires.

The loader saves each section through the staff API, which refuses a section lacking a field the
metadata requires (a `widget-required` widget, or one a `require` rule asks for while its show rules
leave it visible) and checks the whole form again on finalize. The rules are the farmer extension's
own evaluator (form_integrity.py, no database or platform imports), applied to the seeded sections of
farmer_ingestion_intake. Conditional rules count too: a `require` rule fires on the values saved
before it, so each intake is checked as the loader saves it, with the household link a member's
household lookup gets. Reads the seed rows and the loader only.
"""

import importlib.util
import itertools
import json
import re
import sys
import types
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LOADER = ROOT / "docker/db-seed/load_sample_data.py"
SEED = ROOT / "docker/db-seed"
EXTENSION = next((ROOT / "farmer-extension/src").glob("*/"))
METADATA = EXTENSION / "meta_data/register-metadata"
SERVICES = EXTENSION / "register_domain/services"
FORM = "farmer_ingestion_intake"


def load(name, path, package=None):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if package:
        module.__package__ = package
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def loader():
    saved = {name: sys.modules.get(name) for name in ("psycopg2", "sample_loader")}
    sys.modules["psycopg2"] = types.ModuleType("psycopg2")
    try:
        with pytest.MonkeyPatch.context() as env:
            env.syspath_prepend(str(SEED))
            yield load("sample_loader", LOADER)
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


@pytest.fixture(scope="module")
def integrity():
    """The extension's own required-field rules, imported without the platform packages."""
    package = types.ModuleType("seeded_services")
    package.__path__ = [str(SERVICES)]
    sys.modules["seeded_services"] = package
    try:
        load("seeded_services.widget_rules", SERVICES / "widget_rules.py", "seeded_services")
        yield load("seeded_services.form_integrity", SERVICES / "form_integrity.py", "seeded_services")
    finally:
        for name in ("seeded_services", "seeded_services.widget_rules", "seeded_services.form_integrity"):
            sys.modules.pop(name, None)


def insert_rows(table):
    """The rows of a seed file's INSERT: a list of the quoted values, with a JSON column parsed."""
    text = (METADATA / f"{table}.sql").read_text(encoding="utf-8")
    rows, decoder = [], json.JSONDecoder()
    for start in re.finditer(r"^\(", text, re.M):
        values, pos = [], start.end()
        while True:
            if text[pos] == "'":
                if text[pos + 1] == "{":
                    document, pos = decoder.raw_decode(text, pos + 1)
                    values.append(document)
                    pos += 1
                else:
                    end = text.index("'", pos + 1)
                    values.append(text[pos + 1:end])
                    pos = end + 1
            else:
                end = re.compile(r"[,)]").search(text, pos).start()
                values.append(text[pos:end])
                pos = end
            if text[pos] == ")":
                break
            pos += 1
        rows.append(values)
    return rows


@pytest.fixture(scope="module")
def form_sections():
    """The seeded farmer form's sections in order, as form_integrity wants them."""
    form_id = next(r[0] for r in insert_rows("g2p_intake_form_definitions") if r[2] == FORM)
    tabs = [r[0] for r in sorted(insert_rows("g2p_intake_form_ui_tabs"), key=lambda r: int(r[3])) if r[1] == form_id]
    placed = {tab: sorted((r for r in insert_rows("g2p_intake_form_ui_tab_sections") if r[1] == tab),
                          key=lambda r: int(r[3])) for tab in tabs}
    register_rows = {r[1]: r for r in insert_rows("g2p_register_sections")}
    return [{"section_id": r[2], "title": r[2], "schema": register_rows[r[2]][10],
             "register_id": register_rows[r[2]][2], "is_list": register_rows[r[2]][8] == "TRUE"}
            for tab in tabs for r in placed[tab]]


CHAIN = [
    {"unit_id": "ET", "name": "Ethiopia", "level_id": "l0", "level_mnemonic": "country"},
    {"unit_id": "ET01", "name": "Tigray", "level_id": "l1", "level_mnemonic": "region"},
    {"unit_id": "ET0101", "name": "North Western", "level_id": "l2", "level_mnemonic": "zone"},
    {"unit_id": "ET010101", "name": "Tahtay Adiyabo", "level_id": "l3", "level_mnemonic": "woreda"},
    {"unit_id": "ET01010102", "name": "Badme", "level_id": "l4", "level_mnemonic": "kebele"},
]
TODAY = date(2026, 12, 15)


def person(n, household, relationship, nid, gender="MALE", born="1984-08-06"):
    return {"individual_id": f"ETH-IND-{n:04d}", "household_id": household, "given_name": f"Given{n}",
            "fathers_name": f"Father{n}", "gender": gender, "relationship_to_head": relationship,
            "marital_status": "MARRIED", "education_level": "PRIMARY", "disability_status": "NO",
            "birth_date": born, "phone": "+251941923320", "national_id": nid, "geo_pcode": "ET01010102",
            "address_parts": {"house_number": "1145"}, "latitude": 14.4, "longitude": 37.7, "country": "ETH"}


# The ETH-OAN pack's farmer block, key for key (packs/ETH-OAN/samples/farms.json).
FARMER = {"grandfathers_name": "Assefa", "first_name_local": "a", "middle_name_local": "b",
          "last_name_local": "c", "language_spoken": "Tigrinya", "local_language": "Tigrinya",
          "is_psnp_user": True, "is_farmer": True, "farming_type": "mixed_farming",
          "income_sources": ["crop", "livestock"], "identity_document_type": "FAYDA", "phone_type": "primary"}

# A mixed farmer is asked what they grow and keep (the ODK form's crop_name and animal): the loader
# sends the commodities of their crops and the types of their livestock.
FARM = {"farmer": FARMER, "lands": [{"land_ref": "L1", "land_size": 1, "unit": "HECTARE"}],
        "crops": [{"land_ref": "L1", "commodity": "teff"}],
        "livestock": [{"land_ref": "L1", "livestock_type": "cattle", "head_count": 2}]}


def planned(loader, people, households, farms):
    ids = (f"id-{n}" for n in itertools.count(1))
    return loader.plan(people, households, farms, loader.Geography(lambda pcode: CHAIN), TODAY,
                       new_id=lambda: next(ids))


def gaps(loader, integrity, form_sections, intakes):
    """Per intake, what the seeded form requires and the intake does not hold: on each section's save
    (that section's required fields, against what the sections saved before it hold, as the staff API
    checks a save) and on finalize (every section of the form against everything saved)."""
    by_id = {s["section_id"]: s for s in form_sections}
    household_registers = {by_id[s]["register_id"] for s in loader.HOUSEHOLD_SECTIONS}
    # The household a member's intake is saved into: the one its head's intake creates.
    created = {i["household"]: i["household_id"] for i in intakes if i["is_head"]}
    found = {}
    for intake in intakes:
        problems, rows = [], {}
        documents = {"farmer_documents": {loader.IDENTITY_DOCUMENT}}
        for section_id, saved in intake["sections"].items():
            # Saved as the loader saves it: a member's household lookup holds the household link, which
            # is what makes the `require` rules conditioned on it apply.
            saved = loader.household_linked(section_id, saved, None if intake["is_head"] else created.get(intake["household"]))
            section = by_id[section_id]
            register = section["register_id"]
            now = {**rows, register: saved if section["is_list"] else
                   [{**(rows.get(register) or [{}])[0], **saved[0]}]}
            problems += integrity.required_problems(
                [section], now, {section_id: documents.get(section_id, set())}, saving=True,
                optional_registers=household_registers)
            rows = now
        problems += integrity.required_problems(
            form_sections, {r: rows.get(r, []) for r in {s["register_id"] for s in form_sections}}, documents,
            optional_registers=household_registers)
        if problems:
            found[f"{intake['individual_id']} ({'head' if intake['is_head'] else 'member'})"] = \
                list(dict.fromkeys(problems))
    return found


def test_every_sample_intake_fills_every_required_field_of_the_seeded_form(loader, integrity, form_sections):
    people = [person(1, "ETH-HH-001", "SELF", "5026283187200001"),
              person(2, "ETH-HH-001", "CHILD", "7219963949850001", gender="FEMALE", born="2015-01-01"),
              person(3, "ETH-HH-002", "SELF", "5140827619960001")]
    households = [{"household_id": "ETH-HH-001", "head_individual_id": "ETH-IND-0001", "geo_pcode": "ET01010102"},
                  {"household_id": "ETH-HH-002", "head_individual_id": "ETH-IND-0003", "geo_pcode": "ET01010102"}]
    farms = {p["individual_id"]: {"individual_id": p["individual_id"], **FARM} for p in people}
    assert len(form_sections) > 10
    found = gaps(loader, integrity, form_sections, planned(loader, people, households, farms))
    assert not found, json.dumps(found, indent=1)


def test_the_packs_sample_people_fill_every_required_field_of_the_seeded_form(loader, integrity, form_sections):
    samples = loader.OPENG2P_DATA_DIR / "packs" / loader.PACK / "samples"
    if not (samples / "farms.json").is_file():
        pytest.skip("the openg2p-data pack is not checked out here")
    people = json.loads((samples / "individuals.json").read_text(encoding="utf-8"))
    households = json.loads((samples / "households.json").read_text(encoding="utf-8"))
    farms = {f["individual_id"]: f for f in json.loads((samples / "farms.json").read_text(encoding="utf-8"))}
    intakes = planned(loader, people, households, farms)
    found = gaps(loader, integrity, form_sections, intakes)
    assert not found, json.dumps(found, indent=1)


def test_a_member_intake_without_the_relationship_to_the_head_fails_the_conditional_rule(
        loader, integrity, form_sections):
    """The rule that stopped the first load: the relationship is required once the household link is set."""
    people = [person(1, "ETH-HH-001", "SELF", "5026283187200001"),
              person(2, "ETH-HH-001", "CHILD", "7219963949850001", gender="FEMALE", born="2015-01-01")]
    households = [{"household_id": "ETH-HH-001", "head_individual_id": "ETH-IND-0001", "geo_pcode": "ET01010102"}]
    farms = {p["individual_id"]: {"individual_id": p["individual_id"], **FARM} for p in people}
    intakes = planned(loader, people, households, farms)
    assert not gaps(loader, integrity, form_sections, intakes)
    member = next(i for i in intakes if not i["is_head"])
    del member["sections"]["farmer_household_lookup"][0]["relationship_to_head"]
    found = gaps(loader, integrity, form_sections, intakes)
    assert list(found) == ["ETH-IND-0002 (member)"], found
    # The label key of the household lookup's question (relationship_with_household_head), in words.
    assert all("Relationship with household head is required" in problem
               for problem in found["ETH-IND-0002 (member)"])


def test_the_relationship_of_every_sample_member_is_a_value_of_the_seeded_list(loader):
    """The household lookup's select takes the RELATIONSHIP_TO_HEAD codes Master Data seeds
    (packs/ETH-OAN/codelists/relationship_to_head.json in openg2p-data)."""
    codelist = loader.OPENG2P_DATA_DIR / "packs" / loader.PACK / "codelists" / "relationship_to_head.json"
    samples = loader.OPENG2P_DATA_DIR / "packs" / loader.PACK / "samples" / "individuals.json"
    if not (codelist.is_file() and samples.is_file()):
        pytest.skip("the openg2p-data pack is not checked out here")
    codes = {v["value_code"] for v in json.loads(codelist.read_text(encoding="utf-8"))["values"]}
    people = json.loads(samples.read_text(encoding="utf-8"))
    assert {p["relationship_to_head"] for p in people} <= codes
