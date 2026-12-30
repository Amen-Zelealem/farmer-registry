"""PSUT, an ID type in Gen 1, is editable text in the Identity section."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"


def test_psut_is_a_100_character_column_of_farmer_only():
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    farmer = text[text.index('    "Farmer": {'):text.index('\n    },', text.index('    "Farmer": {'))]
    assert '"psut": (String(100), str)' in farmer
    assert text.count('"psut"') == 1


def test_psut_is_editable_text_in_identity_and_not_in_data_migration():
    holding = {key: w for key, row in definitions.sections().items()
               for w in definitions.widgets(row["section_ui_schema"]) if w.get("widget-data-path") == f"{FARMER}.psut"}
    assert list(holding) == ["farmer_ids"]
    widget = holding["farmer_ids"]
    assert widget["widget-data-path"] == f"{FARMER}.psut"
    assert widget["widget"] == "text" and "widget-readonly" not in widget
    assert "widget-data-options" not in widget
    assert widget["widget-data-validation"]["maxLength"] == 100
    assert definitions.sections()["farmer_ids"]["section_ui_schema"]["section-editable"] is True


def test_identity_is_on_normal_and_migration_intake_forms():
    normal = definitions.attached("a1a4d25a-1cd4-4356-abac-72482721")
    migration = definitions.attached("b447ab26-cef8-4fee-b7d6-b9165c066da3")
    assert "farmer_ids" in normal
    assert "farmer_ids" in migration
    assert "farmer_data_migration" not in normal
    assert "farmer_data_migration" in migration


def test_the_source_ids_are_in_no_editable_section_of_the_record():
    ids = {f"{FARMER}.{field}" for field in ("pula_id", "odk_farmer_id", "odk_member_id")}
    sections = {key: definitions.sections()[key]["section_ui_schema"]
                for key in definitions.attached("farmer_farmer_tab", "g2p_register_ui_tab_sections")}
    holding = {key for key, schema in sections.items()
               if ids & {str(w.get("widget-data-path")) for w in definitions.widgets(schema)}}
    assert holding == {"farmer_import_information"}
    assert sections["farmer_import_information"]["section-editable"] is False
    assert [w["widget-id"] for w in definitions.widgets(sections["farmer_ids"])] == ["ids_psut"]


def test_psut_has_a_label():
    assert definitions.translations()["psut"] == "PSUT"
