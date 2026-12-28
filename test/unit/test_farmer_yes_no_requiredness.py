"""The Farmer boolean dropdowns stay required or optional on the same server paths as before."""

import importlib
import sys
import types
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "farmer-extension/tests"))
import definitions  # noqa: E402

EXTENSION = next((ROOT / "farmer-extension/src").glob("*/"))
SERVICES = EXTENSION / "register_domain/services"
MIGRATION_FORM_ID = "2435238a-43be-4547-87a1-711206444afd"
TARGETS = (
    "has_national_id", "is_household_head", "is_psnp_user", "knows_exact_birth_date",
    "has_personal_phone", "other_land_owner", "other_farmer_in_household",
)


@pytest.fixture(scope="module")
def services():
    package = types.ModuleType("yesno_test_services")
    package.__path__ = [str(SERVICES)]
    sys.modules[package.__name__] = package
    try:
        yield (
            importlib.import_module("yesno_test_services.form_integrity"),
            importlib.import_module("yesno_test_services.migration_form"),
        )
    finally:
        for name in tuple(sys.modules):
            if name == package.__name__ or name.startswith(package.__name__ + "."):
                sys.modules.pop(name, None)


def form_sections(form_id):
    form = next(row for row in definitions.rows("g2p_intake_form_definitions") if row["form_id"] == form_id)
    tabs = {row["tab_id"] for row in definitions.rows("g2p_intake_form_ui_tabs") if row["form_id"] == form["form_id"]}
    placed = sorted(
        (row for row in definitions.rows("g2p_intake_form_ui_tab_sections") if row["tab_id"] in tabs),
        key=lambda row: int(row["section_order"]),
    )
    return [definitions.section(row["section_id"]) for row in placed]


def only_widget(node, widget_id):
    if isinstance(node, list):
        return [item for child in node if (item := only_widget(child, widget_id)) is not None]
    if isinstance(node, dict):
        if "widget-id" in node:
            return deepcopy(node) if node["widget-id"] == widget_id else None
        return {key: item for key, child in node.items() if (item := only_widget(child, widget_id)) is not None}
    return node


def widgets(node):
    if isinstance(node, dict):
        if "widget-id" in node:
            yield node
        for child in node.values():
            yield from widgets(child)
    elif isinstance(node, list):
        for child in node:
            yield from widgets(child)


def section_for(section, widget_id, schema=None):
    return {
        "section_id": section["section_id"],
        "title": section["section_description"] or section["section_id"],
        "schema": only_widget(schema or section["section_ui_schema"], widget_id),
        "register_id": section["section_register_id"],
        "is_list": section["is_list"] is True or str(section["is_list"]).upper() == "TRUE",
    }


def target_sections(sections):
    found = {}
    for section in sections:
        for widget in widgets(section["section_ui_schema"]):
            if widget.get("widget-id") in TARGETS:
                found.setdefault(widget["widget-id"], (section, widget))
    return found


def test_farmer_questions_are_required_at_next_and_submit_and_false_is_answered(services):
    integrity, _ = services
    found = target_sections(form_sections("a1a4d25a-1cd4-4356-abac-8782382649"))
    assert set(found) == set(TARGETS)
    for widget_id in TARGETS:
        section, _ = found[widget_id]
        isolated = section_for(section, widget_id)
        register = section["section_register_id"]
        for saving in (True, False):
            for empty in (None, ""):
                assert integrity.required_problems(
                    [isolated], {register: [{widget_id: empty}]}, {}, saving=saving,
                ), (widget_id, saving, empty, next(widgets(isolated["schema"])))
            assert integrity.required_problems(
                [isolated], {register: [{widget_id: False}]}, {}, saving=saving,
            ) == []


def test_data_migration_form_serves_and_checks_seven_optional_questions_but_required_consent(services):
    integrity, migration = services
    sections = form_sections(MIGRATION_FORM_ID)
    found = target_sections(sections)
    assert set(found) == set(TARGETS)
    served = {}
    for widget_id in TARGETS:
        section, _ = found[widget_id]
        schema = migration.for_form(MIGRATION_FORM_ID, section["section_ui_schema"])
        widget = next(widget for widget in widgets(schema) if widget.get("widget-id") == widget_id)
        assert widget.get("widget-required") is False
        assert not any(rule.get("action") == "require"
                       for rule in (widget.get("widget-data-options") or {}).get("actions", []))
        served[widget_id] = (section, schema)
        isolated = section_for(section, widget_id, schema)
        register = section["section_register_id"]
        for saving in (True, False):
            assert integrity.required_problems(
                [isolated], {register: [{widget_id: None}]}, {}, saving=saving,
            ) == []

    consent_section = next(section for section in sections if section["section_id"] == "farmer_consent")
    consent_schema = migration.for_form(MIGRATION_FORM_ID, consent_section["section_ui_schema"])
    consent = next(widget for widget in widgets(consent_schema) if widget.get("widget-id") == "consent_form")
    assert consent.get("widget-required") is True
    assert not any(rule.get("action") == "require"
                   for rule in (consent.get("widget-data-options") or {}).get("actions", []))
    isolated = section_for(consent_section, "consent_form", consent_schema)
    register = consent_section["section_register_id"]
    for saving in (True, False):
        assert integrity.required_problems(
            [isolated], {register: [{"consent_form": None}]}, {}, saving=saving,
        )
