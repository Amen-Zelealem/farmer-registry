"""The data migration related fields: set by the data migration and the integrations (NRLAIS through
the Land API service, the external records import), never by staff. One read-only block below the
documents on the farmer's record and intake form, one section: the farmer's own values, then the
lands' NRLAIS check and the phones' collection date, each a read-only table in it."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
SITE = EXT / "meta_data/site-configuration"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
LAND = "493153d5-07ef-4743-8efd-07f4099772b9"
PHONE = "c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f"
SECTION = "farmer_data_migration"


def _fields_block(register: str) -> str:
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    start = text.index(f'    "{register}": {{')
    return text[start:text.index("\n    },", start)]


def _section(section_id: str) -> tuple:
    """(section_register_id, is_list, weightage, ui) of an OAN section of 15_sections.sql."""
    sql = (SITE / "15_sections.sql").read_text(encoding="utf-8")
    row = re.search(rf"\('{section_id}', '([0-9a-f-]+)', '{section_id}', '[^']*', (true|false), (\d+),\s*'(\{{.*?\}})'\)",
                    sql, re.S)
    assert row, section_id
    return row.group(1), row.group(2) == "true", int(row.group(3)), json.loads(row.group(4))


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
        if widget["widget"] == "table":
            assert widget["widget-data-operations"] == {"add": False, "edit": False, "remove": False}
    sql = "".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.sql"))
    assert "'farmer_data_migration_lands'" not in sql and "'farmer_data_migration_phones'" not in sql


def test_it_shows_every_field_the_lands_and_the_phones_as_tables():
    ui = _section(SECTION)[3]
    shown = {w.get("widget-id") or w.get("column-key") for w in _widgets(ui)}
    assert {"legacy_id", "fayda_validated", "fayda_response", "foundational_id_status", "import_sources", "foundational_id_expiry_date", "is_orphan", "enrichment_status",
            "enrichment_remark", "land_id", "nrlais_status", "nrlais_checked_at", "phone_number",
            "date_collected"} <= shown
    tables = {w["widget-data-path"] for w in _widgets(ui) if w["widget"] == "table"}
    assert tables == {f"{LAND}.records", f"{PHONE}.records"}
    assert "import_source" not in shown  # the channel a record came in by; Source DBs is the migration's field


def test_it_sits_below_the_documents_on_the_record_and_the_intake_form():
    sql = (SITE / "20_layout.sql").read_text(encoding="utf-8")
    assert f"('farmer_farmer_tab__{SECTION}', 'farmer_farmer_tab', '{SECTION}', 40)" in sql
    assert f"('farmer_intake__{SECTION}', '{SECTION}', 110)" in sql


def test_the_phones_table_is_unchanged():
    """The collection date is shown only in the data migration block. The NRLAIS check is also on the
    Lands table, which the NRLAIS integration adds it to (62_nrlais_land_columns.sql)."""
    for name in ("10_sections.sql", "17_multi_choice.sql", "91_table_format_checks.sql"):
        assert "date_collected" not in (SITE / name).read_text(encoding="utf-8"), name
    assert "nrlais" not in (SITE / "10_sections.sql").read_text(encoding="utf-8")


def test_the_seed_checks_know_the_sections():
    checks = (SITE / "90_checks.sql").read_text(encoding="utf-8")
    assert checks.count(f"'{SECTION}'") >= 3


def test_they_have_labels():
    labels = ("farmer_data_migration", "fin", "fayda_validated", "fayda_response", "foundational_id_status", "import_sources", "foundational_id_expiry_date", "enrichment_status",
              "enrichment_remark", "is_orphan", "date_collected", "nrlais_status", "nrlais_checked_at")
    for name in ("30_translations.sql", "80_label_casing.sql"):
        text = (SITE / name).read_text(encoding="utf-8")
        for label in labels:
            assert f'"{label}": "' in text, (name, label)


def test_the_tables_are_spaced_apart():
    """The staff UI puts a top margin on the lands and phones table panels (panelSpacing.ts)."""
    ui = (ROOT / "ui/staff-ui/overrides/src/oan/widgets/panelSpacing.ts").read_text(encoding="utf-8")
    spaced = re.search(r"SPACED_PANELS = \[(.*?)\]", ui).group(1)
    sql = (SITE / "15_sections.sql").read_text(encoding="utf-8")
    for panel in ("farmer_data_migration_lands", "farmer_data_migration_phones"):
        assert f"'{panel}'" in spaced and f'"panel-id": "{panel}"' in sql, panel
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
    sql = "".join(p.read_text(encoding="utf-8") for p in SITE.glob("1*.sql"))
    assert '"widget-id": "fin"' not in sql and '"column-key": "fin"' not in sql
    assert "The FIN is not shown on any screen" in (SITE / "90_checks.sql").read_text(encoding="utf-8")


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


def test_the_fayda_check_sits_above_the_expiry_date():
    """Gen1 shows Status, Fayda Validated and Fayda Response on the ID, next to its expiry date."""
    ui = _section(SECTION)[3]
    order = [w.get("widget-id") for w in _widgets(ui) if w.get("widget-id")]
    at = order.index("foundational_id_expiry_date")
    assert order[at - 3:at] == ["fayda_validated", "fayda_response", "foundational_id_status"]


def test_fayda_validated_is_yes_or_no():
    section_register, _, _, ui = _section(SECTION)
    rules = _widget_rules()
    rule = rules.collect_rules([(section_register, ui)])[FARMER]["fayda_validated"]
    for value in (True, False, None):
        assert rules.check_record({"internal_record_id": "f1", "fayda_validated": value}, {"fayda_validated": rule}) == []
    assert rules.check_record({"internal_record_id": "f1", "fayda_validated": "maybe"}, {"fayda_validated": rule})


def test_the_lands_open_text_columns():
    """Soil fertility, current land use and means of acquisition take Gen 1's wording as it is."""
    multi = (SITE / "17_multi_choice.sql").read_text(encoding="utf-8")
    assert "IN ('soil_fertility', 'current_land_use', 'means_of_acquisition')" in multi
    assert "(c - 'widget-data-source')" in multi and '"widget": "text"' in multi
    assert '"attribute_id": "SOIL_FERTILITY"' not in multi
    checks = (SITE / "91_table_format_checks.sql").read_text(encoding="utf-8")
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
                   '"rid_status": (String, str)', '"rid_description": (Text, str)', '"rid_expiry_date": (Date, date)'):
        assert column in farmer, column


def test_the_fan_and_rid_details_are_shown_read_only_and_the_fin_details_are_not():
    ui = _section(SECTION)[3]
    shown = {w.get("widget-id"): w for w in _widgets(ui) if w.get("widget-id")}
    for name in ("foundational_id_description", "rid_status", "rid_description", "rid_expiry_date"):
        assert shown[name]["widget-readonly"] is True and shown[name]["widget-data-path"] == f"{FARMER}.{name}", name
    assert shown["rid_expiry_date"]["widget"] == "date"
    sql = "".join(p.read_text(encoding="utf-8") for p in SITE.glob("1*.sql"))
    for name in ("fin_status", "fin_description", "fin_expiry_date"):
        assert f'"widget-id": "{name}"' not in sql and f'"column-key": "{name}"' not in sql, name
    assert "^fin(_status|_description|_expiry_date)?$" in (SITE / "90_checks.sql").read_text(encoding="utf-8")


def test_the_fan_and_rid_details_have_labels():
    for name in ("30_translations.sql", "80_label_casing.sql"):
        text = (SITE / name).read_text(encoding="utf-8")
        for label in ("foundational_id_description", "rid_status", "rid_description", "rid_expiry_date"):
            assert f'"{label}": "' in text, (name, label)


def test_the_gen1_farmer_id_is_kept_for_reference():
    """legacy_farmer_id: the farmer's Gen1 Farmer ID (res.partner.farmer_id), shown read-only under the Legacy ID, labelled "Legacy Farmer Id"."""
    assert '"legacy_farmer_id": (String, str)' in _fields_block("Farmer")
    ui = _section(SECTION)[3]
    order = [w.get("widget-id") for w in _widgets(ui) if w.get("widget-id")]
    assert order[order.index("legacy_id") + 1] == "legacy_farmer_id"
    widget = next(w for w in _widgets(ui) if w.get("widget-id") == "legacy_farmer_id")
    assert widget["widget-readonly"] is True and widget["widget-data-path"] == f"{FARMER}.legacy_farmer_id"
    for name in ("30_translations.sql", "80_label_casing.sql"):
        assert '"legacy_farmer_id": "Legacy Farmer Id"' in (SITE / name).read_text(encoding="utf-8"), name
