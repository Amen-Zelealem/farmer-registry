"""The ODK survey ID and the import source are set by ODK or an import, never typed on a manual intake.

docs/imported-records-intake.md says the import source is stored and not shown on the form (line 39) and that
the ODK ACK ID is filled from the imported line (line 77). The seeded section keeps both stored and read-only,
shows each only when it holds a value and disables it then, so a manual web intake has nothing to edit and an ODK or import
intake still shows what was set. Reads the seed rows only: no database, no platform packages.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = next((ROOT / "farmer-extension/src").glob("*/meta_data/register-metadata"))
FORM = "farmer_ingestion_intake"
SECTION = "farmer_reference_id"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"


def rows(table):
    text = (SEED / f"{table}.sql").read_text(encoding="utf-8")
    body = text.split(" VALUES", 1)[1].split("ON CONFLICT", 1)[0]
    return [re.findall(r"'([^']*)'", line) for line in body.splitlines() if line.startswith("(")]


def section_widgets():
    text = (SEED / "g2p_register_sections.sql").read_text(encoding="utf-8")
    start = text.index(f"('{FARMER}','{SECTION}'")
    blob = text[text.index("'{", start) + 1:text.index("}',", start) + 1]
    widgets = []

    def walk(node):
        if isinstance(node, dict):
            widgets.extend(node.get("widgets", []))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(blob))
    return {w["widget-id"]: w for w in widgets}


def test_the_section_is_on_the_seeded_farmer_form():
    form_id = next(r[0] for r in rows("g2p_intake_form_definitions") if r[2] == FORM)
    tabs = {r[0] for r in rows("g2p_intake_form_ui_tabs") if r[1] == form_id}
    assert SECTION in {r[2] for r in rows("g2p_intake_form_ui_tab_sections") if r[1] in tabs}


def test_survey_id_and_import_source_are_read_only_and_shown_only_when_set():
    widgets = section_widgets()
    assert set(widgets) == {"odk_farmer_id", "import_source"}
    for name, widget in widgets.items():
        path = f"{FARMER}.{name}"
        assert widget["widget-readonly"] is True
        assert widget["widget-required"] is False
        assert widget["widget-data-path"] == path
        # `show` and `disable` set different things (visible, enabled), so both hold. The staff form showed the
        # inputs editable on an ODK intake although they are read-only here; the library disables an input
        # when a `disable` rule matches (`disabled: !isEnabled || widget-readonly`).
        condition = {"field": path, "operator": "notEmpty"}
        assert widget["widget-data-options"]["actions"] == [
            {"action": "show", "condition": condition}, {"action": "disable", "condition": condition}]
