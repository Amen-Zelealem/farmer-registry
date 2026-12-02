"""Tests for the OAN wording of the farmer extension's check messages.

    uv run --no-project --with pytest pytest farmer-extension/tests
"""

import ast
import importlib.util
import re
from pathlib import Path

_PATH = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension/register_domain/services/upstream_messages.py"
_spec = importlib.util.spec_from_file_location("upstream_messages", _PATH)
upstream_messages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(upstream_messages)
reword = upstream_messages.reword


def test_core_attribute_choice_names_field_and_fix():
    text = "record 0: gender='unknown' is not a value of GENDER (permitted: FEMALE, MALE)"
    assert reword(text, {"gender": "Gender"}) == 'Gender: "unknown" is not one of the choices. Pick one from the list.'


def test_core_attribute_problems_join_without_splitting_quoted_values():
    text = (
        "record 0: gender='bad; choice' is not a value of GENDER (permitted: FEMALE, MALE); "
        'record 1: education_level="not valid" is not a value of EDUCATION_LEVEL (permitted: PRIMARY)'
    )
    assert reword(text, {"gender": "Gender", "education_level": "Education Level"}) == (
        'Gender: "bad; choice" is not one of the choices. Pick one from the list.; '
        'Education Level: "not valid" is not one of the choices. Pick one from the list.'
    )


def test_core_missing_master_data_is_actionable():
    text = "Attribute validation is enabled, but Master Data has no attribute values configured"
    assert reword(text) == upstream_messages.MDS_UNAVAILABLE
    assert "Try again" in reword(text) and "support" in reword(text)


def test_core_mds_transport_failure_does_not_expose_transport_details():
    text = "Master Data API request failed: /attributes/get_attribute_values (HTTP 503)"
    assert reword(text) == upstream_messages.MDS_UNAVAILABLE


def test_core_choice_message_uses_translation():
    text = "record 0: gender='unknown' is not a value of GENDER (permitted: MALE)"
    assert reword(text, {"gender": "Gender", "upstream_mds_option": "{label}: select a listed value instead of {value}."}) == (
        "Gender: select a listed value instead of unknown.")

# Upstream messages that already say what to do, so they are not reworded.
ALREADY_EXPLAINED = (
    "were entered; the members must match the size of the group",
    "update the members or the size so they match",
    "add every member of the household, including the head",
    "(select the land in the row)",
    # Crop, livestock and farm-input rows that do not belong to the farmer (land_link_validation.py).
    "a row does not belong to this farmer. Add the row again from the farmer's record.",
    "is not a phone number",
)


def _upstream_messages():
    """Every message the farmer extension passes to validation_error, with
    each f-string placeholder filled by a sample value."""
    # These are the Farmer validators whose messages pass through reword().
    validators = (
        *_PATH.parent.glob("g2p_register_domain_service_*.py"),
        _PATH.with_name("domain_validation_utils.py"),
        _PATH.with_name("household_submission_validation.py"),
        _PATH.with_name("land_link_validation.py"),
    )
    for path in validators:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "validation_error" and node.args):
                continue
            yield path.name, _text(node.args[0])


def _text(node) -> str:
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "head_count" for v in node.values)
    if isinstance(node, ast.BinOp):
        return _text(node.left) + _text(node.right)
    return "head_count"


def test_every_upstream_message_is_reworded_or_already_says_what_to_do():
    unexplained = [
        (name, message) for name, message in _upstream_messages()
        if reword(message) == message and not any(hint in message for hint in ALREADY_EXPLAINED)
    ]
    assert unexplained == []


def test_a_reworded_message_names_the_field_and_the_fix():
    assert reword("birth_date must not be in the future") == (
        "Birth date: the date is in the future. Enter the real birth date, today or earlier.")


def test_a_field_named_in_the_message_is_shown_by_its_label():
    words = {"head_count": "Head Count"}
    assert reword("head_count must not be negative", words) == "Head Count: must not be negative. Enter 0 or more."
    assert reword("gender must be one of FEMALE, MALE", {"gender": "Gender"}) == (
        "Gender: not one of the choices. Pick one from the list.")


def test_missing_household_fields_are_listed_by_label():
    words = {"size_of_group": "Size of group", "headship_type": "Headship type"}
    assert reword("Required household fields missing: size_of_group, headship_type", words) == (
        "Household: Size of group, Headship type are empty. Fill them in before submitting.")


def test_a_language_rewords_by_key():
    words = {"upstream_land_size": "Land Size: enter more than 0"}
    assert reword("land_size must be greater than zero when provided", words) == "Land Size: enter more than 0"


def test_an_unknown_message_is_left_as_it_is():
    assert reword("Something else went wrong; try again") == "Something else went wrong; try again"


def test_every_entry_has_a_unique_key_and_a_valid_pattern():
    keys = [key for key, _, _ in upstream_messages.REWORDED]
    assert len(keys) == len(set(keys))
    for _, pattern, _ in upstream_messages.REWORDED:
        re.compile(pattern)


def test_the_member_count_message_keeps_its_numbers():
    assert reword("Members entered: 2 male / 1 female, but the household says 1 male / 2 female") == (
        "Household members: 2 male and 1 female are entered, but the household says 1 male and 2 female. "
        "Correct the members' gender or the household's counts so they match.")


def test_an_unknown_household_id_says_the_household_was_not_found():
    text = "link_internal_record_id '00000000-0000-4000-8000-000000000000' does not exist in register 'Household'"
    assert reword(text) == "Household not found. Check the household ID."


def test_an_unknown_parent_of_another_register_names_that_register():
    assert reword("link_internal_record_id 'x' does not exist in register 'FarmerPhone'") == (
        "Farmer phone not found. Check the farmer phone ID.")


def test_an_unknown_household_message_uses_the_translation():
    text = "link_internal_record_id 'x' does not exist in register 'Household'"
    assert reword(text, {"upstream_link_not_found": "No such {register_lower}."}) == "No such household."

def test_the_finalize_members_message_with_its_count_is_reworded():
    # What finalize raised on New Dev on 16 Nov: the size and a hint after '; '.
    text = ("Household members must be entered before the submission can be finalized (3 expected); "
            "add every member of the household, including the head")
    assert reword(text) == (
        "Household members: none are entered (3 expected). Add every member, including the head, before submitting.")
    assert reword("Household members must be entered before the submission can be finalized") == (
        "Household members: none are entered. Add every member, including the head, before submitting.")


def test_the_members_count_message_is_reworded():
    text = "Household size_of_group is 3 but 1 member(s) were entered; the members must match the size of the group"
    assert reword(text).startswith("Household members: 1 entered, but the household size is 3.")


def test_every_problem_of_a_joined_refusal_is_reworded():
    text = ("Farmer location: Kebele is empty; Household information must be entered before the submission "
            "can be finalized; Household size_of_group is 2 but 1 member(s) were entered; the members must "
            "match the size of the group")
    assert reword(text) == (
        "Farmer location: Kebele is empty; "
        "Household: the household information is empty. Fill it in before submitting.; "
        "Household members: 1 entered, but the household size is 2. Add or remove members, or correct the "
        "household size, so they match.")
    assert reword("Something unknown; another") == "Something unknown; another"


def test_the_household_s_own_member_count_check_is_said_plainly():
    text = ("size_of_group is 3 but 2 household member(s) are recorded; "
            "update the members or the size so they match")
    assert reword(text) == ("Household members: 2 entered, but the household size is 3. Add or remove members, "
                            "or correct the household size, so they match.")


def test_a_row_on_a_land_that_is_not_the_farmer_s_names_no_internal_id():
    text = ("Crop rows must be attached to one of the farmer's lands (select the land in the row); "
            "not a land: 2b7c1e4a-0000-4000-8000-000000000001")
    said = reword(text)
    assert said == "Crop: a row's plot is not one of the farmer's lands. Pick the plot again in each row."
    assert "2b7c1e4a" not in said


def test_a_field_without_a_label_is_named_in_words_not_by_its_column():
    assert upstream_messages.readable("birth_date") == "Birth date"
    assert upstream_messages.readable("Gender") == "Gender"
    assert reword("number_of_cattle must be a whole number") == (
        "Number of cattle: is not a whole number. Enter digits only, for example 12.")
