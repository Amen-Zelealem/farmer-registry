"""The English names and the phone number take the formats of Gen1 form 2.4.6, and nothing else.

Gen1 (project 7, farmer_profile 2.4.6) constrains
  /data/basic_info/personal_info/first_name_english, father_name_english, grandfather_name_english
      regex(., '^[a-zA-Z\\s]*$')
  /data/basic_info/personal_info/primary_phone_number, other_phone_number, secondary_phone_number
      regex(., '^251\\d{9}$')
  /data/national_id_section/national_fan  regex(., '^\\d{16}$')
The web form's patterns (register-metadata/g2p_register_sections.sql) are the same classes with the web's
100-character limit and "not only spaces" guard. The server-side rule of the farmer extension
(name_rules.py: any script, apostrophes and hyphens) is the one Crop applies and is not changed here.

The patterns are read from the seeded sections and run with the extension's own evaluator
(widget_rules.py, the Python twin of the staff UI's checks).
"""

import importlib.util
import json
import re
import sys
import types

import pytest
from openg2p_registry_farmer_extension.odk import transform as odk
from test_sample_required_fields import EXTENSION, SERVICES, insert_rows

ENGLISH = ("first_name", "middle_name", "last_name")
FAN_PATTERN = "^[0-9]{16}$"


@pytest.fixture(scope="module")
def rules():
    spec = importlib.util.spec_from_file_location("gen1_widget_rules", SERVICES / "widget_rules.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen1_widget_rules"] = module
    spec.loader.exec_module(module)
    sections = {r[1]: r for r in insert_rows("g2p_register_sections")}
    return module, sections


def field_rules(module, sections, section_id):
    row = sections[section_id]
    return module.collect_rules([(row[2], row[10])]).get(row[2], {})


@pytest.mark.parametrize("name", ["Abebe", "Abebe Kebede", "ABEBE kebede", "Abebe  Kebede", "Abebe\tKebede"])
def test_english_names_take_latin_letters_and_whitespace(rules, name):
    module, sections = rules
    for section in ("farmer_personal_details", "household_household_household_member_section_02"):
        found = field_rules(module, sections, section)
        record = {field: name for field in ENGLISH if field in found}
        assert record and not module.check_record(record, found), section


@pytest.mark.parametrize("name", ["O'Neil", "Abebe-Kebede", "Abebe’s", "José", "አበበ",
                                  "Abebe2", "E2E Test", "A" * 101])
def test_english_names_refuse_everything_else(rules, name):
    module, sections = rules
    for section in ("farmer_personal_details", "household_household_household_member_section_02"):
        found = field_rules(module, sections, section)
        record = {field: name for field in ENGLISH if field in found}
        problems = module.check_record(record, found)
        assert len(problems) >= len(record), (section, name, problems)
        assert all("English letters" in p or "too long" in p for p in problems), problems


def test_the_message_says_what_to_enter(rules):
    module, sections = rules
    found = field_rules(module, sections, "farmer_personal_details")
    problems = module.check_record({"first_name": "O'Neil"}, found)
    assert problems and "Use English letters only (A to Z) and spaces." in problems[0]


def test_the_names_in_the_farmers_language_keep_their_rule(rules):
    module, sections = rules
    found = field_rules(module, sections, "farmer_personal_details")
    record = {"first_name_local": "O'Neil", "middle_name_local": "አበበ", "last_name_local": "Abebe-Kebede"}
    assert not module.check_record(record, found)


def phone_pattern(sections):
    row = sections["farmer_phones"]
    table = next(w for w in _all(row[10]) if w.get("widget") == "dialog-table")
    column = next(c for c in table["widget-data-columns"] if c["column-key"] == "phone_number")
    return column["widget-data-validation"]


def _all(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _all(value)
    elif isinstance(node, list):
        for value in node:
            yield from _all(value)


@pytest.mark.parametrize("number, ok", [
    ("251912345678", True), ("251712345678", True), ("251812345678", True),
    ("0912345678", False), ("+251912345678", False), ("912345678", False), ("25191234567", False),
    ("2519123456789", False), ("251 912345678", False), ("251-912345678", False), ("", False)])
def test_the_phone_takes_251_and_nine_digits_only(rules, number, ok):
    _, sections = rules
    validation = phone_pattern(sections)
    assert bool(re.fullmatch(validation["pattern"], number)) is ok, number
    assert validation["maxLength"] == 12
    assert validation["patternMessage"] == "Enter the phone as 251 followed by 9 digits, for example 251912345678."


@pytest.mark.parametrize("fan, ok", [("1234567890123456", True), ("123456789012", False), ("12345678901234567", False),
                                     ("123456789012345", False), ("12345678901234AB", False), ("1234 5678 9012 3456", False)])
def test_the_fan_takes_gen1s_sixteen_digits(rules, fan, ok):
    """national_fan: regex(., '^\\d{16}$'); the form's [0-9]{16} is the same for digits."""
    module, sections = rules
    found = field_rules(module, sections, "farmer_identity")["foundational_id"]
    assert found["pattern"] == FAN_PATTERN
    assert found["patternMessage"] == "Enter the 16-digit FAN, digits only."
    problems = module.check_record({"foundational_id": fan}, {"foundational_id": found})
    assert (not problems) is ok, problems


def odk_identity(**national):
    answers = {"basic_info": {"personal_info": {"first_name_english": "Abebe", "father_name_english": "Kebede",
                                                 "grandfather_name_english": "Alemu", "gender": "male"},
                              "locale_info": {"language": "Amharic"}},
               "household_questions": {"household_head": "yes"}, "national_id_section": national}
    return odk.intake_sections(answers)["farmer_identity"][0]


def test_a_12_digit_number_sent_as_the_fan_is_saved_as_the_fin_not_refused(rules):
    """ODK and file imports: a 12-digit value is a FIN. It never reaches the FAN field, so the intake saves;
    any other wrong length is sent as the FAN and the form's rule refuses that section (held as a draft)."""
    module, sections = rules
    found = field_rules(module, sections, "farmer_identity")
    for field in ("national_fan", "national_fin", "national_uid"):
        row = odk_identity(**{field: "123456789012"})
        assert row.get("fin") == "123456789012" and "foundational_id" not in row, field
        assert not module.check_record(row, found)
    row = odk_identity(national_fan="1234567890123")
    assert row["foundational_id"] == "1234567890123"
    assert module.check_record(row, found)
    row = odk_identity(national_fan="1234567890123456")
    assert row["foundational_id"] == "1234567890123456" and not module.check_record(row, found)


def test_an_odk_intake_of_gen1_still_saves_with_its_names_and_phones(rules):
    """The transform keeps the letters Gen1 allowed and sends the phones as the 9 national digits."""
    module, sections = rules
    answers = {"basic_info": {"personal_info": {"first_name_english": "Abebe Girma", "father_name_english": "Kebede",
                                                 "grandfather_name_english": "Alemu", "gender": "male",
                                                 "date_of_birth": "1980-01-02",
                                                 "primary_phone_number": "251911000001",
                                                 "secondary_phone_number": "251922000002"},
                              "locale_info": {"language": "Amharic"}},
               "household_questions": {"household_head": "yes"}}
    out = odk.intake_sections(answers)
    personal = out["farmer_personal_details"][0]
    assert not module.check_record(personal, field_rules(module, sections, "farmer_personal_details"))
    assert [p["phone_number"] for p in out["farmer_phones"]] == ["911000001", "922000002"]


def test_the_server_still_reads_a_phone_typed_with_zero_or_plus(rules):
    """Imports and partner messages may send 0912... or +251912...; the phone service stores the national digits."""
    package = types.ModuleType("gen1_register_domain")
    package.__path__ = [str(EXTENSION / "register_domain")]
    sys.modules["gen1_register_domain"] = package
    spec = importlib.util.spec_from_file_location("gen1_register_domain.derived", EXTENSION / "register_domain/derived.py")
    derived = importlib.util.module_from_spec(spec)
    derived.__package__ = "gen1_register_domain"
    sys.modules["gen1_register_domain.derived"] = derived
    spec.loader.exec_module(derived)
    for typed in ("0912345678", "+251912345678", "251912345678", "912345678", "+251 91 234 5678"):
        assert derived.normalize_phone(typed, "ET") == ("912345678", "+251912345678"), typed


def test_the_language_other_value_is_the_one_the_pack_and_the_transform_use(rules):
    """The form tests Other (LANGUAGE code in the ETH-OAN pack); the transform maps ODK's other to it."""
    _, sections = rules
    text = json.dumps(sections["farmer_location"][10])
    assert text.count('"value": "Other"') >= 4 and '"value": "OTHER"' not in text
    assert odk.code("other", odk.LANGUAGES) == "Other"
    assert odk.code("Afaan Oromoo", odk.LANGUAGES) == "Afaan Oromoo"
