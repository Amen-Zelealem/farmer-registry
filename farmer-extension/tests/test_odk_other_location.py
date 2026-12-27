"""An ODK woreda or kebele answered "other" (form 2.4.4) is the "Other" unit of openg2p-data #118 under the unit
picked above it: odk_to_farmer_intake.j2 builds it, as the ingestion worker renders the template, so an ODK farmer's
typed name shows as a web farmer's. Synthetic submissions only (fixtures/odk_2_4_4_*_submission.json)."""
import copy
import json
from pathlib import Path

from jinja2 import Environment, StrictUndefined

from openg2p_registry_farmer_extension.odk.transform import intake_sections

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Environment(undefined=StrictUndefined).from_string(
    (ROOT / "src/openg2p_registry_farmer_extension/templates/odk_to_farmer_intake.j2").read_text())
SUBMISSION = json.loads((Path(__file__).parent / "fixtures/odk_2_4_4_rid_submission.json").read_text(encoding="utf-8"))


def located(**answers):
    """The farmer_location row the worker saves for the fixture with these location answers."""
    submission = copy.deepcopy(SUBMISSION)
    submission["basic_info"]["locale_info"].update(answers)
    row = json.loads(TEMPLATE.render(expanded={**submission, "oan_intake_sections": intake_sections(submission)}))
    location = row["farmer_location"][0]
    path = [u["level_value_id"] for u in json.loads(location["geo_code_hierarchy_json"])["hierarchy"]]
    return location, path


def test_an_other_woreda_and_kebele_are_the_other_units_under_the_zone():
    location, path = located(woreda="other", kebele="other")
    assert path == ["ET04", "ET0408", "ET0408_OTHER_WOREDA", "ET0408_OTHER_WOREDA_OTHER_KEBELE"]
    assert location["geo_lowest_level_value_id"] == "ET0408_OTHER_WOREDA_OTHER_KEBELE"
    assert (location["other_woreda"], location["other_kebele"]) == ("Sample Woreda", "Sample Kebele")


def test_an_other_kebele_of_a_listed_woreda_is_its_other_kebele():
    location, path = located(woreda="040801", kebele="other")
    assert path == ["ET04", "ET0408", "040801", "040801_OTHER_KEBELE"]
    assert location["geo_lowest_level_value_id"] == "040801_OTHER_KEBELE"


def test_the_kebele_of_an_other_woreda_is_its_other_kebele():
    _, path = located(woreda="other", kebele="040801101")
    assert path == ["ET04", "ET0408", "ET0408_OTHER_WOREDA", "ET0408_OTHER_WOREDA_OTHER_KEBELE"]


def test_a_region_or_zone_other_ends_the_location():
    assert located(zone="other", woreda="other", kebele="other")[1] == ["ET04"]


def test_a_listed_location_is_left_as_the_transform_made_it():
    submission = copy.deepcopy(SUBMISSION)
    submission["basic_info"]["locale_info"].update(woreda="040801", kebele="040801101")
    sections = intake_sections(submission)
    row = json.loads(TEMPLATE.render(expanded={**submission, "oan_intake_sections": copy.deepcopy(sections)}))
    assert row["farmer_location"] == sections["farmer_location"]
