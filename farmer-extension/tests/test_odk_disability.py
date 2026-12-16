"""The web intake asks disability as the Gen1 ODK form 2.4.6 does: Yes or No, and the type and
the severity when it is Yes. An ODK answer reaches the same fields."""
import json
from pathlib import Path

from openg2p_registry_farmer_extension.odk.transform import SECTIONS, intake_sections

SRC = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
DISABLED = f"{FARMER}.disabled"


def _section_widgets(section_id):
    sql = (SRC / "meta_data/register-metadata/g2p_register_sections.sql").read_text(encoding="utf-8")
    row = sql.index(f"('{FARMER}','{section_id}'")
    start = sql.index("'{", row) + 1
    end = sql.index("}',FALSE", start) + 1
    found = {}

    def walk(node):
        if isinstance(node, dict):
            if "widget-id" in node:
                found[node["widget-id"]] = node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(sql[start:end]))
    return found


def _rules(widget):
    return {a["action"]: a["condition"] for a in widget.get("widget-data-options", {}).get("actions", [])}


def test_the_intake_asks_disability_yes_or_no_and_requires_the_answer():
    disabled = _section_widgets("farmer_socio_economic_health")["disabled"]
    assert disabled["widget"] == "radio" and disabled["widget-required"] is True
    assert disabled["widget-data-path"] == DISABLED
    assert [o["value"] for o in disabled["widget-data-source"]["options"]] == [True, False]


def test_the_type_and_severity_are_shown_and_required_only_for_yes():
    widgets = _section_widgets("farmer_socio_economic_health")
    for widget_id, attribute in (("disability_type", "DISABILITY_DOMAIN"), ("disability_severity", "DISABILITY_SEVERITY")):
        widget = widgets[widget_id]
        assert widget["widget-data-source"]["params"] == {"attribute_id": attribute}
        rules = _rules(widget)
        yes = {"field": DISABLED, "value": True, "operator": "equals"}
        assert rules == {"show": yes, "require": yes}


def test_the_odk_answers_reach_the_same_fields():
    out = intake_sections({"meta": {"instanceID": "uuid:d"}, "basic_info": {"personal_info": {
        "disability": "yes", "disability_type": "VISION", "disability_severity": "SOME_DIFFICULTY"}}})
    row = out[SECTIONS[5]][0]
    assert (row["disabled"], row["disability_type"], row["disability_severity"]) == (True, "VISION", "SOME_DIFFICULTY")
    out = intake_sections({"meta": {"instanceID": "uuid:d"}, "basic_info": {"personal_info": {"disability": "no"}}})
    assert out[SECTIONS[5]][0]["disabled"] is False
