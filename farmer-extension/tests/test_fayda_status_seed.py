from pathlib import Path


EXTENSION = Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_farmer_extension"


def test_fayda_codes_have_translation_keys_and_readable_text():
    sql = (EXTENSION / "meta_data" / "registry-configurations" / "registry_languages.sql").read_text(
        encoding="utf-8"
    )
    for code in ("ID_CHANGED", "BAD_FORMAT", "NIDP_ERROR", "NO_STATUS"):
        assert f'"fayda_response_{code}": "' in sql


def test_read_only_fayda_response_uses_coded_text_variant():
    metadata = (EXTENSION / "meta_data" / "register-metadata" / "g2p_register_sections.sql").read_text(
        encoding="utf-8"
    )
    start = metadata.index('"widget-id": "national_id_fayda_response"')
    widget_start = metadata.rfind('"widget": "', 0, start)
    widget_end = metadata.index('"widget-id":', start + len('"widget-id": "national_id_fayda_response"'))
    widget = metadata[widget_start:widget_end]

    assert '"widget": "text"' in widget
    assert '"widget-variant": "oan-coded-readonly-text"' in widget
    assert '"oan-coded-readonly-text": "fayda_response_"' in widget
    assert '"widget-readonly": true' in widget
    assert '"widget-data-source"' not in widget
