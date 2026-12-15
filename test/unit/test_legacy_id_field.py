"""The Legacy ID is a column of both the Farmer and the Household register: an editable text box in the
household information, and read only in the farmer's data migration related fields."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
HOUSEHOLD = "9055ab43-c85d-4833-bd00-ca657bb72644"


def _fields_block(register: str) -> str:
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    start = text.index(f'    "{register}": {{')
    return text[start:text.index("\n    },", start)]


def test_legacy_id_is_a_column_of_farmer_and_household():
    for register in ("Farmer", "Household"):
        assert '"legacy_id": (String, str)' in _fields_block(register), register


def _widget(section_id, widget_id):
    schema = definitions.section(section_id)["section_ui_schema"]
    return next(w for w in definitions.widgets(schema) if w.get("widget-id") == widget_id)


def test_legacy_id_widget_is_editable_text_in_the_household_section():
    widget = _widget("household_information", "legacy_id")
    assert widget["widget-data-path"] == f"{HOUSEHOLD}.legacy_id"
    assert widget["widget"] == "text" and widget["widget-readonly"] is False
    assert widget["widget-required"] is False


def test_the_farmers_legacy_id_is_read_only_in_the_data_migration_section():
    widget = _widget("farmer_data_migration", "legacy_id")
    assert widget["widget-data-path"] == f"{FARMER}.legacy_id" and widget["widget-readonly"] is True


def test_legacy_id_has_a_label():
    assert definitions.translations()["legacy_id"] == "Legacy ID"
