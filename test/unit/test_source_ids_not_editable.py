"""The ODK survey ID and the import source are set by ODK or an import, never typed on a manual intake.

docs/imported-records-intake.md says the ODK ACK ID is filled from the imported line (line 77). Both are
read-only, so a manual web intake has nothing to edit. The ODK survey ID stays in the Reference ID section, shown
only when it holds a value; the import source is in the Import Information section with the source databases,
always shown, as the API field mapping asks. Reads the seed rows only: no database, no platform packages.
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


def section_widgets(section=SECTION):
    text = (SEED / "g2p_register_sections.sql").read_text(encoding="utf-8")
    start = text.index(f"('{FARMER}','{section}'")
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


def test_the_survey_id_is_read_only_and_shown_only_when_set():
    widgets = section_widgets()
    assert set(widgets) == {"odk_farmer_id"}
    path = f"{FARMER}.odk_farmer_id"
    widget = widgets["odk_farmer_id"]
    assert (widget["widget-readonly"], widget["widget-required"], widget["widget-data-path"]) == (True, False, path)
    assert widget["widget-data-options"]["actions"] == [
        {"action": "show", "condition": {"field": path, "operator": "notEmpty"}}]


def test_the_import_source_is_read_only_and_always_shown_in_import_information():
    widgets = section_widgets("farmer_import_information")
    paths = {w["widget-data-path"] for w in widgets.values()}
    assert paths == {f"{FARMER}.import_source", f"{FARMER}.import_sources"}
    for widget in widgets.values():
        assert widget["widget-readonly"] is True and widget["widget-required"] is False
        # Always shown, and disabled whatever it holds: no show rule, one disable rule that always holds.
        assert widget["widget-data-options"]["actions"] == [{"action": "disable", "condition": {
            "field": widget["widget-data-path"], "operator": "notEquals", "value": "__never__"}}]
