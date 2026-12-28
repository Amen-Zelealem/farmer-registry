"""The web intake is never stricter than the ODK form.

For each question that both of them ask, the web form (register-metadata) requires an
answer only where the XLSForm does too. The web requires less since it took Gen1's
required fields; a web rule the ODK form does not have would refuse its submissions.
"""

import sys
import re
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
INTAKE_TAB = "a1a4d25a-1cd4-4356-abac-72482721"
FORM = REPO / "odk/ATI_Farmers_Profile_ODK_Form_v4.xlsx"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"

# web widget id -> (ODK question, when it is mandatory)
# "always", or (question it depends on, the answer that makes it mandatory)
PAIRS = {
    "has_national_id": ("national_id", "always"),
    "foundational_id": ("national_uid", ("has_national_id", True)),
    "rid": ("national_rid", ("has_national_id", False)),
    "farming_type": ("farming_type", "always"),
    "language_spoken": ("language", "always"),
    "source_of_income": ("income_source", "always"),
    "is_household_head": ("household_head", "always"),
}
# web question -> ODK question, and the web value -> the ODK choice name
ANSWERS = {"has_national_id": ("national_id", {True: "yes", False: "no"})}


def seed_widgets():
    """Every widget of the Farmer intake form, by widget id."""
    found = {}
    for section_id in definitions.attached(INTAKE_TAB):
        for widget in definitions.widgets(definitions.section(section_id)["section_ui_schema"]):
            if "widget-id" in widget:
                found.setdefault(widget["widget-id"], {}).update(widget)
    return found


def _is_always_required_self_sentinel(widget, condition):
    return (condition.get("operator") == "notEquals"
            and condition.get("field") == widget.get("widget-data-path")
            and condition.get("value") == "__required__")


def web_rule(widget):
    """When the web makes this widget mandatory: "always", (field, value) or None."""
    if widget.get("widget-required"):
        return "always"
    options = widget.get("widget-data-options") or {}
    actions = options.get("actions") or ([options] if options.get("action") else [])
    for action in actions:
        if action.get("action") == "require":
            condition = action["condition"]
            if _is_always_required_self_sentinel(widget, condition):
                return "always"
            # "empty" only relaxes a requirement (the FAN is spared when a FIN is held, the map pin when
            # the record is imported): the web asks for less than ODK, never for more.
            if condition.get("operator") == "empty":
                continue
            assert condition.get("operator") == "equals", condition
            return condition["field"].split(".")[-1], condition["value"]
    return None


def odk_rows():
    sheet = openpyxl.load_workbook(FORM, read_only=True)["survey"]
    rows = list(sheet.iter_rows(values_only=True))
    head = [str(c).strip() if c else "" for c in rows[0]]
    return {
        str(r[head.index("name")]).strip(): dict(zip(head, r))
        for r in rows[1:]
        if r[head.index("name")]
    }


def odk_rule(row):
    """When ODK makes this question mandatory: "always", (question, choice) or None."""
    if str(row.get("required") or "").strip().lower() not in ("yes", "true", "true()"):
        return None
    relevant = str(row.get("relevant") or "").strip()
    if not relevant:
        return "always"
    match = re.fullmatch(r"\$\{(\w+)\}\s*=\s*'([^']*)'", relevant)
    assert match, f"relevant too complex to compare: {relevant}"
    return match.group(1), match.group(2)


@pytest.fixture(scope="module")
def web():
    return seed_widgets()


@pytest.fixture(scope="module")
def odk():
    return odk_rows()


@pytest.mark.parametrize("widget_id", sorted(PAIRS))
def test_the_web_requires_an_answer_only_where_odk_does(widget_id, web, odk):
    question, _ = PAIRS[widget_id]
    assert question in odk, f"{question} is not in the ODK form"
    web_says = web_rule(web.get(widget_id, {}))
    if web_says is None:
        return
    odk_says = odk_rule(odk[question])
    if web_says != "always":
        field, value = web_says
        odk_field, choices = ANSWERS[field]
        web_says = (odk_field, choices[value])
    assert odk_says in ("always", web_says), f"web {widget_id}: {web_says}, ODK {question}: {odk_says}"


def test_the_rid_is_asked_only_of_a_farmer_with_no_fayda_id(web):
    """As the ODK form asks it (national_rid, relevant ${national_id}='no'): shown and required for No
    only. A RID held by a farmer who answers Yes is hidden, and cleared when the section is saved."""
    actions = web["rid"]["widget-data-options"]["actions"]
    no = {"field": f"{FARMER}.has_national_id", "operator": "equals", "value": False}
    assert [a["condition"] for a in actions if a["action"] == "show"] == [no]
    assert [a["condition"] for a in actions if a["action"] == "require"] == [no]
