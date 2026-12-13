"""PSUT, an ID type in Gen 1, is a free-text column shown read-only in the data migration related fields section."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"


def test_psut_is_a_100_character_column_of_farmer_only():
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    farmer = text[text.index('    "Farmer": {'):text.index('\n    },', text.index('    "Farmer": {'))]
    assert '"psut": (String(100), str)' in farmer
    assert text.count('"psut"') == 1


def test_psut_widget_is_read_only_text_with_max_100_in_the_data_migration_section():
    site = EXT / "meta_data/site-configuration"
    assert '"widget-id": "psut"' not in (site / "12_form_sections.sql").read_text(encoding="utf-8")
    sql = (site / "15_sections.sql").read_text(encoding="utf-8")
    section = re.search(r"\('farmer_data_migration', .*?\)\s*(?:,|;|ON)", sql, re.S).group(0)
    widget = re.search(r'\{[^{}]*"widget-id": "psut"[^{}]*\{[^{}]*\}\}', section).group(0)
    assert f'"widget-data-path": "{FARMER}.psut"' in widget
    assert '"widget": "text"' in widget and '"widget-readonly": true' in widget
    assert '"maxLength": 100' in widget


def test_psut_has_a_label():
    for name in ("30_translations.sql", "80_label_casing.sql"):
        assert '"psut": "PSUT"' in (EXT / "meta_data/site-configuration" / name).read_text(encoding="utf-8")
