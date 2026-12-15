""""Head of household" in the members tables reads Yes or No, and stays a boolean.

The members table prints a cell as it is unless the column is a select, which
it shows by its option label; a boolean column read "true" / "false".
"""

import sys
import importlib.util
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

SECTIONS = {"farmer_household_household_member_section_02", "household_household_household_member_section_02"}
MEMBER_REGISTER = "52979fdd-220c-48dd-8de0-0a434e786427"

_spec = importlib.util.spec_from_file_location(
    "widget_rules", Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension/register_domain/services/widget_rules.py")
widget_rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(widget_rules)


def seed_sections() -> dict[str, dict]:
    return {key: row["section_ui_schema"] for key, row in definitions.sections().items() if key in SECTIONS}


def columns(schema):
    if isinstance(schema, dict):
        for column in schema.get("widget-data-columns") or []:
            yield column
        for value in schema.values():
            yield from columns(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from columns(value)


def test_the_head_column_is_a_yes_no_select_with_boolean_values():
    sections = seed_sections()
    assert set(sections) == SECTIONS
    for schema in sections.values():
        [head] = [c for c in columns(schema) if c.get("column-key") == "is_head"]
        assert head["widget"] == "select" and "widget-data-format" not in head
        assert head["widget-data-source"] == {"type": "static", "options": [
            {"label": "YES", "value": True}, {"label": "NO", "value": False}]}
        assert head["widget-data-default"] is False


def test_the_server_still_takes_true_and_false_and_refuses_text():
    rules = widget_rules.collect_rules([(MEMBER_REGISTER, s) for s in seed_sections().values()])
    field_rules = rules[MEMBER_REGISTER]
    # The other required columns are reported alike for every answer; only the
    # head answer differs.
    yes = widget_rules.check_record({"is_head": True}, field_rules, {})
    assert widget_rules.check_record({"is_head": False}, field_rules, {}) == yes
    refused = widget_rules.check_record({"is_head": "maybe"}, field_rules, {})
    assert [p for p in refused if p not in yes] and all("maybe" not in p for p in yes)
