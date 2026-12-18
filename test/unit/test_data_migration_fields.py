"""The data migration related fields: set by the data migration and the integrations (NRLAIS through
the Land API service, the external records import), never by staff. One read-only block below the
documents on the farmer's record and intake form, one section: the farmer's own values, then the
lands' NRLAIS check and the phones' collection date, each a read-only table in it."""

import sys
import importlib.util
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
CHECKS = ROOT / "ci/validation/seed_checks"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
LAND = "493153d5-07ef-4743-8efd-07f4099772b9"
PHONE = "c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f"
CROP = "5fa096f8-ffdc-4b0a-ab16-9ca386c23310"
LIVESTOCK = "4bcb88a3-fc5e-44d2-abc6-e2c68670c5bb"
MEMBER = "52979fdd-220c-48dd-8de0-0a434e786427"
SECTION = "farmer_data_migration"


def _fields_block(register: str) -> str:
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    start = text.index(f'    "{register}": {{')
    return text[start:text.index("\n    },", start)]


def _section(section_id: str) -> tuple:
    """(section_register_id, is_list, weightage, ui) of a seeded section."""
    row = definitions.section(section_id)
    return (row["section_register_id"], row["is_list"] == "TRUE", int(row["section_weightage"]),
            row["section_ui_schema"])


def _shown(*section_ids) -> set:
    """Widget ids and column keys of the sections (all of them when none is named)."""
    rows = definitions.sections()
    return {w.get("widget-id") or w.get("column-key") for key in (section_ids or rows)
            for w in definitions.widgets(rows[key]["section_ui_schema"])}


def _widgets(node):
    if isinstance(node, dict):
        if "widget" in node:
            yield node
        for value in node.values():
            yield from _widgets(value)
    elif isinstance(node, list):
        for value in node:
            yield from _widgets(value)


def test_the_columns():
    farmer = _fields_block("Farmer")
    for column in ('"is_orphan": (Boolean, bool)', '"foundational_id_expiry_date": (Date, date)',
                   '"import_sources": (JSON, list[str])', '"enrichment_status": (String, str)',
                   '"enrichment_remark": (Text, str)', '"import_source": (String, str)',
                   '"fin": (String, str)', '"fayda_validated": (Boolean, bool)', '"fayda_response": (String, str)',
                   '"foundational_id_status": (String, str)'):
        assert column in farmer, column
    land = _fields_block("Land")
    assert '"nrlais_status": (String, str)' in land
    assert '"nrlais_checked_at": (DateTime(timezone=True), datetime)' in land
    assert '"date_collected": (Date, date)' in _fields_block("FarmerPhone")


def test_one_read_only_section_not_scored():
    section_register, listed, weightage, ui = _section(SECTION)
    assert (section_register, listed, weightage) == (FARMER, False, 0)
    assert ui["section-editable"] is False and ui["section-title"] == SECTION
    for widget in _widgets(ui):
        assert widget.get("widget-readonly") is True, widget.get("widget-id") or widget.get("column-key")
        if widget["widget"] in ("table", "dialog-table"):
            assert widget["widget-data-operations"] == {"add": False, "edit": False, "remove": False}
    assert not {"farmer_data_migration_lands", "farmer_data_migration_phones"} & set(definitions.sections())


def test_it_shows_only_the_migration_fields_and_no_table():
    """The integrations' fields are in their own sections (National ID Information, Import Information,
    Identity, Land Information); the migration's own fields stay here; each field is on one section only."""
    ui = _section(SECTION)[3]
    shown = {w.get("widget-id") or w.get("column-key") for w in _widgets(ui)}
    assert {"legacy_id", "legacy_farmer_id", "household_legacy_id", "enrichment_status",
            "enrichment_remark", "legacy_state", "registration_date", "occupation"} <= shown
    assert not {"fayda_validated", "fayda_response", "foundational_id_status", "foundational_id_expiry_date",
                "foundational_id_description", "rid_status", "rid_description", "rid_expiry_date", "import_sources", "psut",
                "is_orphan", "land_id", "nrlais_status", "nrlais_checked_at", "phone_number", "date_collected"} & shown
    assert not [w for w in _widgets(ui) if w["widget"] in ("table", "dialog-table")]


def test_it_sits_below_the_documents_on_the_record_and_the_migration_form():
    placed = {row["tab_section_id"]: (row["tab_id"], row["section_id"], row["section_order"])
              for row in definitions.rows("g2p_register_ui_tab_sections")}
    assert placed[f"farmer_farmer_tab__{SECTION}"] == ("farmer_farmer_tab", SECTION, "40")
    placed = {row["tab_section_id"]: (row["section_id"], row["section_order"])
              for row in definitions.rows("g2p_intake_form_ui_tab_sections")}
    assert placed[f"farmer_migration_intake__{SECTION}"] == (SECTION, "110")


def test_the_migration_check_fields_are_read_only_where_staff_check_them():
    """The legacy state, registration date and occupation of the farmer, the certificate of each land, the
    Ethiopian-calendar dates of each crop and livestock row and the registration date of each member."""
    ui = _section(SECTION)[3]
    placed = {}
    for section in ("farmer_lands", "farmer_phones", "farmer_crops_intake", "farmer_livestock_intake",
                    "household_household_household_member_section_02"):
        for table in (w for w in _widgets(_section(section)[3]) if w["widget"] == "dialog-table"):
            placed[table["widget-data-path"]] = {c["column-key"]: c for c in table["widget-data-columns"]}
    # Each row's migration check is a read-only column of its own table.
    for path, column in ((f"{LAND}.records", "certificate_provided"), (f"{PHONE}.records", "date_collected"),
                         (f"{CROP}.records", "planted_date_ec"), (f"{LIVESTOCK}.records", "collected_date_ec"),
                         (f"{MEMBER}.records", "registration_date")):
        assert placed[path][column]["widget-readonly"] is True, column
    assert "certificate_provided" in placed[f"{LAND}.records"]
    assert "planted_date_ec" in placed[f"{CROP}.records"]
    assert "collected_date_ec" in placed[f"{LIVESTOCK}.records"]
    assert "registration_date" in placed[f"{MEMBER}.records"]
    own = {w["widget-id"]: w["widget-data-path"] for w in _widgets(ui) if w.get("widget-id")}
    for field in ("legacy_state", "registration_date", "occupation"):
        assert own[field] == f"{FARMER}.{field}", field
    # Internal, or hidden for another reason (the FIN stays hidden; disability is not migrated).
    assert not {"odk_instance_id", "is_duplicated", "national_id_masked", "fin_expiry_date", "is_disabled"} & _shown()


def test_the_phones_table_shows_the_collection_date():
    """The collection date the data import sends is a read-only column of the phones table; the NRLAIS
    check is on the Lands table only."""
    assert "date_collected" in _shown("farmer_phones") and "date_collected" not in _shown(SECTION)
    assert not any(str(name).startswith("nrlais") for name in _shown("farmer_phones", SECTION))


def test_the_seed_checks_know_the_sections():
    checks = (CHECKS / "90_checks.sql").read_text(encoding="utf-8")
    assert checks.count(f"'{SECTION}'") >= 3


def test_they_have_labels():
    labels = ("farmer_data_migration", "fin", "fayda_validated", "fayda_response", "foundational_id_status", "import_sources", "foundational_id_expiry_date", "enrichment_status",
              "enrichment_remark", "is_orphan", "date_collected", "nrlais_status", "nrlais_checked_at", "legacy_state",
              "registration_date", "occupation", "certificate_provided", "planted_date_ec", "collected_date_ec")
    for label in labels:
        assert definitions.translations().get(label), label


def test_the_tables_are_spaced_apart():
    """The staff UI puts a top margin on the lands and phones table panels (panelSpacing.ts)."""
    ui = (ROOT / "ui/staff-ui/overrides/src/oan/widgets/panelSpacing.ts").read_text(encoding="utf-8")
    spaced = re.search(r"SPACED_PANELS = \[(.*?)\]", ui).group(1)
    ui_json = json.dumps(_section(SECTION)[3])
    for panel in ("farmer_data_migration_lands", "farmer_data_migration_phones"):
        assert f"'{panel}'" in spaced and f'"panel-id": "{panel}"' in ui_json, panel
    assert "installPanelSpacing();" in (ROOT / "ui/staff-ui/overrides/src/oan/widgets/register.ts").read_text()


def _widget_rules():
    path = EXT / "register_domain/services/widget_rules.py"
    spec = importlib.util.spec_from_file_location("widget_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _coded_values():
    path = EXT / "register_domain/services/coded_values.py"
    spec = importlib.util.spec_from_file_location("coded_values", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_fin_is_not_shown_on_any_screen():
    """The FIN is kept for partners and the channels but hidden, whether a farmer has one or not."""
    assert "fin" not in _shown()
    assert "The FIN is not shown on any screen" in (CHECKS / "90_checks.sql").read_text(encoding="utf-8")


def test_the_server_keeps_the_fin_to_12_digits_and_optional():
    """With no widget, the FIN's rule is on the server (coded_values.fin_problem), for farmers and members."""
    coded = _coded_values()
    say = _widget_rules()._Say({"fin": "FIN"})
    for good in ("123456789012", None, ""):
        assert coded.fin_problem({"fin": good}, say) is None, good
    for wrong in ("12345678901", "1234567890123", "1234567890123456", "12345678901A", "1234 5678 9012"):
        assert coded.fin_problem({"fin": wrong}, say) == f'FIN: "{wrong}" is not a FIN. A FIN is 12 digits.', wrong
    text = (EXT / "register_domain/services/coded_values.py").read_text(encoding="utf-8")
    assert 'if register in ("Farmer", "HouseholdMember"):' in text


def test_the_fayda_check_is_in_national_id_information_only():
    """NIDP's answer (status, validated, response, expiry) is shown with the Fayda ID, not in the migration block."""
    nid = {w.get("widget-data-path", "").split(".")[-1] for w in _widgets(_section("farmer_identity")[3])
           if isinstance(w.get("widget-data-path"), str)}
    assert {"foundational_id_expiry_date", "foundational_id_status", "fayda_validated", "fayda_response"} <= nid
    assert not {"fayda_validated", "fayda_response", "foundational_id_status"} & _shown(SECTION)


def test_fayda_validated_is_yes_or_no():
    section_register, _, _, ui = _section("farmer_identity")
    rules = _widget_rules()
    rule = rules.collect_rules([(section_register, ui)])[FARMER]["fayda_validated"]
    for value in (True, False, None):
        assert rules.check_record({"internal_record_id": "f1", "fayda_validated": value}, {"fayda_validated": rule}) == []
    assert rules.check_record({"internal_record_id": "f1", "fayda_validated": "maybe"}, {"fayda_validated": rule})


def test_the_lands_open_text_columns():
    """Soil fertility, current land use and means of acquisition take Gen 1's wording as it is."""
    columns = {c["column-key"]: c for c in _widgets(_section("farmer_lands")[3]) if c.get("column-key")}
    for field in ("soil_fertility", "current_land_use", "means_of_acquisition"):
        assert columns[field]["widget"] == "text" and "widget-data-source" not in columns[field], field
    checks = (CHECKS / "91_table_format_checks.sql").read_text(encoding="utf-8")
    assert "'SOIL_FERTILITY'" not in checks and "A land column is not open text" in checks
    coded = (EXT / "register_domain/services/coded_values.py").read_text(encoding="utf-8")
    land = coded[coded.index('    "Land": {'):coded.index("    },", coded.index('    "Land": {'))]
    for field in ("soil_fertility", "current_land_use", "means_of_acquisition"):
        assert f'"{field}"' not in land, field  # the server takes any text


def test_each_fayda_identifier_has_its_status_description_and_expiry_date():
    """As Gen1 keeps them on each ID (g2p.reg.id): the FAN's status and expiry date existed already."""
    farmer = _fields_block("Farmer")
    for column in ('"foundational_id_description": (Text, str)',
                   '"fin_status": (String, str)', '"fin_description": (Text, str)', '"fin_expiry_date": (Date, date)',
                   '"rid_status": (String, str)', '"rid_description": (Text, str)', '"rid_expiry_date": (Date, date)',
                   '"rid_validated": (Boolean, bool)', '"rid_response": (String, str)'):
        assert column in farmer, column


def test_the_fan_and_rid_details_are_shown_read_only_and_the_fin_details_are_not():
    """NIDP's FAN and RID details, the RID expiry date with them, are in National ID Information; the FIN's are
    not on any form (their values are kept)."""
    shown = {w["widget-data-path"].split(".")[-1]: w for w in _widgets(_section("farmer_identity")[3])
             if isinstance(w.get("widget-data-path"), str)}
    for name in ("foundational_id_description", "rid_status", "rid_description", "rid_expiry_date", "rid_validated",
                 "rid_response"):
        assert shown[name]["widget-readonly"] is True and shown[name]["widget-data-path"] == f"{FARMER}.{name}", name
    assert shown["rid_expiry_date"]["widget"] == "date"
    order = [path.split(".")[-1] for path in (w.get("widget-data-path") for w in _widgets(_section("farmer_identity")[3]))
             if isinstance(path, str) and path.split(".")[-1].startswith("rid_")]
    assert order == ["rid_expiry_date", "rid_status", "rid_validated", "rid_description", "rid_response"]  # as the Fayda ID's
    assert not {"fin_status", "fin_description", "fin_expiry_date"} & _shown()
    assert not {"fin_status", "fin_description", "fin_expiry_date"} & set(shown)
    assert "^fin(_status|_description|_expiry_date)?$" in (CHECKS / "90_checks.sql").read_text(encoding="utf-8")


def test_the_fan_and_rid_details_have_labels():
    for label in ("foundational_id_description", "rid_status", "rid_description", "rid_expiry_date", "rid_validated",
                  "rid_response"):
        assert definitions.translations().get(label), label


def test_the_gen1_farmer_id_is_kept_for_reference():
    """legacy_farmer_id: the farmer's Gen1 Farmer ID (res.partner.farmer_id), shown read-only under the Legacy ID, labelled "Legacy Farmer Id"."""
    assert '"legacy_farmer_id": (String, str)' in _fields_block("Farmer")
    ui = _section(SECTION)[3]
    order = [w.get("widget-id") for w in _widgets(ui) if w.get("widget-id")]
    assert order[order.index("legacy_id") + 1] == "legacy_farmer_id"
    widget = next(w for w in _widgets(ui) if w.get("widget-id") == "legacy_farmer_id")
    assert widget["widget-readonly"] is True and widget["widget-data-path"] == f"{FARMER}.legacy_farmer_id"
    assert definitions.translations()["legacy_farmer_id"] == "Legacy Farmer Id"


def test_a_changed_rid_clears_the_rids_validated_and_response_with_its_other_details():
    """The trigger that resets the Fayda status on an ID change must reset every RID column the form shows."""
    sql = (EXT / "data_migrations/67_fayda_id_changed.sql").read_text(encoding="utf-8")
    block = sql[sql.index("IF rid_changed THEN"):sql.index("END IF;", sql.index("IF rid_changed THEN"))]
    for column in ("rid_status", "rid_description", "rid_expiry_date", "rid_validated", "rid_response"):
        assert f"NEW.{column} := NULL;" in block, column
        assert f"'{column}'" in sql, column


def test_is_orphan_is_a_read_only_column_of_the_lands_table():
    """Shown in the Lands table, not as a separate field beside it."""
    ui = _section("farmer_lands")[3]
    tables = [w for w in _widgets(ui) if w["widget"] == "dialog-table"]
    column = next(c for c in tables[0]["widget-data-columns"] if c["column-key"] == "is_orphan")
    assert column["widget-readonly"] is True
    assert "lands_is_orphan" not in {w.get("widget-id") for w in _widgets(ui)}
