"""The names written in the farmer's language and in Amharic, keyed on the Local Language.

Gen1 2.4.6 (project 7, farmer_profile) asks the Amharic names when `local_language` is empty or
Amharic, and the `*_other` names when it is set and not Amharic. The staff form's widget library
(@openg2p/registry-widgets 1.2.0, `evaluateWidgetConditions`) evaluates a widget's rules in order
and the last show/hide, and the last require, decides: repeated `equals` rules are not ORed, and a
rule has one condition, so neither "empty or Amharic" nor "set and not Amharic" can be written.
What metadata can say is one `require` rule: the three Amharic names are required when the Local
Language is Amharic (a language Fayda answers with Amharic names). The names in the farmer's
language keep their fixed label and are never hidden or required, because a record that has no
Local Language (every intake that does not ask it) must still save, and a hidden column is
dropped from a saved row.

These tests apply the farmer extension's own evaluator (form_integrity.py, the Python twin of the
widget library's) to the seeded `farmer_personal_details` section.
"""

import json

import pytest
from openg2p_registry_farmer_extension.odk.transform import intake_sections
import test_sample_required_fields as seeded

# The seeded form and the extension's evaluator, as the sample-intake test loads them.
form_sections = seeded.form_sections
integrity = seeded.integrity

REGISTER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
LANGUAGE = f"{REGISTER}.local_language"
AMHARIC_NAMES = ("first_name_amharic", "father_name_amharic", "grandfather_name_amharic")
LOCAL_NAMES = ("first_name_local", "middle_name_local", "last_name_local")


@pytest.fixture(scope="module")
def personal(form_sections):
    return next(s for s in form_sections if s["section_id"] == "farmer_personal_details")


def widgets(section):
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

    walk(section["schema"])
    return found


def problems(integrity, section, record):
    return integrity.required_problems([section], {REGISTER: [record]}, {})


def test_the_amharic_names_are_required_when_the_local_language_is_amharic(personal):
    for field in AMHARIC_NAMES:
        options = widgets(personal)[field]["widget-data-options"]
        assert options == {"actions": [{"action": "require", "condition":
                                        {"field": LANGUAGE, "operator": "equals", "value": "Amharic"}}]}


def test_the_names_in_the_farmers_language_are_neither_hidden_nor_required(personal):
    for field in LOCAL_NAMES:
        widget = widgets(personal)[field]
        assert not widget.get("widget-required")
        actions = (widget["widget-data-options"].get("actions") or [widget["widget-data-options"]])
        assert {a["action"] for a in actions} == {"disable"}  # only the Fayda lock


BASE = {"first_name": "Abebe", "middle_name": "Kebede", "last_name": "Alemu", "gender": "Male",
        "knows_exact_birth_date": False, "estimated_age": 40}
AMHARIC = {"first_name_amharic": "አበበ", "father_name_amharic": "ከበደ", "grandfather_name_amharic": "አለሙ"}


def amharic_gaps(integrity, personal, record):
    return [p for p in problems(integrity, personal, record) if "amharic" in p.lower()]


def test_a_farmer_with_amharic_as_local_language_needs_the_amharic_names(integrity, personal):
    found = amharic_gaps(integrity, personal, {**BASE, "local_language": "Amharic"})
    assert len(found) == 3, found
    assert not amharic_gaps(integrity, personal, {**BASE, "local_language": "Amharic", **AMHARIC})


@pytest.mark.parametrize("language", ["", None, "Afaan Oromoo", "Somali", "Tigrinya", "Afar", "Sidamo", "Other"])
def test_any_other_local_language_saves_without_amharic_names(integrity, personal, language):
    """An ODK intake (the transform sends the Amharic names Gen1 asked), a file import (it has no Amharic
    name column) and a form that never asks the Local Language all stay savable."""
    assert not amharic_gaps(integrity, personal, {**BASE, "local_language": language})


def test_repeated_equals_rules_are_not_ored(integrity):
    """Why one rule: the last show (and the last require) decides, as in the widget library."""
    def rules(action):
        return [{"action": action, "condition": {"field": LANGUAGE, "operator": "equals", "value": v}}
                for v in ("Afaan Oromoo", "Somali", "Tigrinya", "Afar")]

    widget = {"widget": "text", "widget-id": "x", "widget-data-options": {"actions": rules("show") + rules("require")}}
    states = {v: integrity.widget_state(widget, {REGISTER: {"local_language": v}})
              for v in ("Afaan Oromoo", "Somali", "Tigrinya", "Afar", "Amharic")}
    assert [v for v, state in states.items() if state == (True, True)] == ["Afar"]


def odk(local_language, names):
    """An ODK intake of Gen1 2.4.6 for a head, as the transform maps it."""
    answers = {"basic_info": {"personal_info": {"first_name_english": "Abebe", "father_name_english": "Kebede",
                                                 "grandfather_name_english": "Alemu", "gender": "male",
                                                 "date_of_birth": "1980-01-02", **names},
                              "locale_info": {"language": "Amharic", "local_language": local_language,
                                              "region_code": "ET01", "zone_code": "ET0101",
                                              "woreda_code": "ET010101", "kebele_code": "ET01010102"}},
               "household_questions": {"household_head": "yes"}}
    return intake_sections(answers)


@pytest.mark.parametrize("local_language, names", [
    ("Amharic", AMHARIC),
    ("", AMHARIC),
    ("Afaan Oromoo", {"first_name_other": "Abbabaa", "father_name_other": "Kabbadaa",
                      "grandfather_name_other": "Alamuu"}),
])
def test_odk_made_intakes_satisfy_the_rule(integrity, personal, local_language, names):
    sections = odk(local_language, names)
    record = {**sections["farmer_location"][0], **sections["farmer_personal_details"][0]}
    json.dumps(record)  # the row is plain JSON, as the ingest sends it
    assert not amharic_gaps(integrity, personal, record), record
