"""PSUT, an ID type in Gen 1, is a free-text column shown read-only in the data migration related fields section."""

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


def test_psut_widget_is_read_only_text_with_max_100_in_the_data_migration_section():
    holding = {key: w for key, row in definitions.sections().items()
               for w in definitions.widgets(row["section_ui_schema"]) if w.get("widget-data-path") == f"{FARMER}.psut"}
    assert list(holding) == ["farmer_data_migration"]
    widget = holding["farmer_data_migration"]
    assert widget["widget-data-path"] == f"{FARMER}.psut"
    assert widget["widget"] == "text" and widget["widget-readonly"] is True
    assert widget["widget-data-validation"]["maxLength"] == 100


def test_psut_has_a_label():
    assert definitions.translations()["psut"] == "PSUT"
