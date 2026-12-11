"""The Legacy ID is a column of both the Farmer and the Household register: an editable text box in the
household information, and read only in the farmer's data migration related fields."""

import re
from pathlib import Path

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


def test_legacy_id_widget_is_editable_text_in_the_household_section():
    sql = (EXT / "meta_data/site-configuration/12_form_sections.sql").read_text(encoding="utf-8")
    row = re.search(r"\('household_information', '[^']+', \d+, \d+,\s*'(\{[^']*\"widget-id\": \"legacy_id\"[^']*\})'\)", sql)
    assert row
    widget = row.group(1)
    assert f'"widget-data-path": "{HOUSEHOLD}.legacy_id"' in widget
    assert '"widget": "text"' in widget and '"widget-readonly": false' in widget
    assert '"widget-required": false' in widget
    assert f"{FARMER}.legacy_id" not in sql  # the farmer's is in the data migration section


def test_the_farmers_legacy_id_is_read_only_in_the_data_migration_section():
    sql = (EXT / "meta_data/site-configuration/15_sections.sql").read_text(encoding="utf-8")
    section = re.search(r"\('farmer_data_migration', .*?\)\s*(?:,|;|ON)", sql, re.S).group(0)
    widget = re.search(r'\{"widget": "text", "widget-id": "legacy_id"[^}]*\}', section).group(0)
    assert f'"widget-data-path": "{FARMER}.legacy_id"' in widget and '"widget-readonly": true' in widget


def test_legacy_id_has_a_label():
    assert '"legacy_id": "Legacy ID"' in (EXT / "meta_data/site-configuration/30_translations.sql").read_text(encoding="utf-8")
