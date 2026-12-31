import json
import re
from pathlib import Path


EXTENSION = Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_farmer_extension"


def _default_domain_translation():
    sql = (EXTENSION / "meta_data" / "registry-configurations" / "registry_languages.sql").read_text(
        encoding="utf-8"
    )
    row = sql[sql.index("VALUES") :]
    core_start = row.index("TRUE,'{") + len("TRUE,'")
    _, core_length = json.JSONDecoder().raw_decode(row[core_start:])
    domain_start = row.index("'{", core_start + core_length) + 1
    translation, _ = json.JSONDecoder().raw_decode(row[domain_start:])
    return translation


def test_every_field_and_section_key_in_import_messages_has_a_default_label():
    sections = (EXTENSION / "meta_data" / "register-metadata" / "g2p_register_sections.sql").read_text(
        encoding="utf-8"
    )
    keys = set(re.findall(r'"(?:widget-label|section-title)"\s*:\s*"([^"]+)"', sections))
    translations = _default_domain_translation()

    assert keys <= translations.keys(), sorted(keys - translations.keys())
