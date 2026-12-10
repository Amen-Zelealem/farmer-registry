"""The NRLAIS fields the Land API service sets: the land's NRLAIS status and when it was checked,
read-only in the Lands table, and the Farmer's NRLAIS orphan flag, stored only."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
SITE = EXT / "meta_data/site-configuration"


def _fields_block(register: str) -> str:
    text = (EXT / "register_domain/fields.py").read_text(encoding="utf-8")
    start = text.index(f'    "{register}": {{')
    return text[start:text.index("\n    },", start)]


def test_the_land_has_its_nrlais_status_and_check_time():
    land = _fields_block("Land")
    assert '"nrlais_status": (String, str)' in land
    assert '"nrlais_checked_at": (DateTime(timezone=True), datetime)' in land


def test_the_farmer_has_the_orphan_flag():
    assert '"is_orphan": (Boolean, bool)' in _fields_block("Farmer")


def test_the_lands_table_shows_them_read_only():
    sql = (SITE / "10_sections.sql").read_text(encoding="utf-8")
    for field in ("nrlais_status", "nrlais_checked_at"):
        cell = re.search(rf'\{{"widget": "text", "column-key": "{field}"[^}}]*\}}', sql)
        assert cell, field
        assert '"widget-readonly": true' in cell.group(0) and f'"widget-data-path": "{field}"' in cell.group(0)


def test_they_come_last_in_the_lands_table_and_its_check():
    for name in ("17_multi_choice.sql", "91_table_format_checks.sql"):
        sql = (SITE / name).read_text(encoding="utf-8")
        assert "'certificate_storage_id', 'remark', 'nrlais_status', 'nrlais_checked_at']" in sql, name


def test_the_orphan_flag_has_no_widget():
    for path in SITE.glob("*.sql"):
        assert "is_orphan" not in path.read_text(encoding="utf-8"), path.name


def test_they_have_labels():
    translations = (SITE / "30_translations.sql").read_text(encoding="utf-8")
    casing = (SITE / "80_label_casing.sql").read_text(encoding="utf-8")
    for field in ("nrlais_status", "nrlais_checked_at"):
        assert f'"{field}": "NRLAIS ' in translations and f'"{field}": "NRLAIS ' in casing, field
