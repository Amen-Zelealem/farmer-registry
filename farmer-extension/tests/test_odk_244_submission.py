"""A synthetic submission of the Gen1 ODK form farmer_profile_test 2.4.4, as ODK Central sends it, passed through
the transform: every question the form asks reaches its Farmer intake field.

The fixtures hold no real person: names, numbers and ids are made up. `odk_2_4_4_asked_paths.json` lists the
questions 2.4.4 shows to the enumerator (not the hidden groups, the calculates or the confirm fields); a test
checks that the fixtures answer every one of them, so a question added to the form is added here too."""
import json
from pathlib import Path

from openg2p_registry_farmer_extension.odk.members import additional_farmers
from openg2p_registry_farmer_extension.odk.transform import SECTIONS, intake_sections

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NAMES = ("fan", "rid", "registered_head", "registered_member")


def load(name):
    return json.loads((FIXTURES / f"odk_2_4_4_{name}_submission.json").read_text(encoding="utf-8"))


def leaves(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from leaves(value, f"{prefix}{key}/")
    elif isinstance(node, list):
        for value in node:
            yield from leaves(value, prefix)
    else:
        yield prefix[:-1]


def only(rows):
    assert len(rows) == 1, rows
    return rows[0]


def test_the_fixtures_answer_every_question_the_form_asks():
    asked = json.loads((FIXTURES / "odk_2_4_4_asked_paths.json").read_text(encoding="utf-8"))
    answered = {path for name in NAMES for path in leaves(load(name))}
    unanswered = [path for path in asked
                  if path not in answered and not any(a.startswith(path + "/") for a in answered)]
    assert unanswered == []


def test_a_farmer_with_a_fan_reaches_every_section():
    sections = intake_sections(load("fan"))
    assert set(sections) == set(SECTIONS)
    assert only(sections["farmer_consent"]) == {"consent_form": True}
    assert only(sections["farmer_household_lookup"]) == {"is_household_head": True}
    identity = only(sections["farmer_identity"])
    assert identity["foundational_id"] == "1234567890123456" and identity["has_national_id"] is True
    assert "rid" not in identity
    assert identity["odk_farmer_id"] == "SMP-2026-0001" and identity["import_source"] == "ODK"
    assert identity["odk_instance_id"] == "uuid:00000000-0000-4000-8000-000000000244"
    assert identity["enumerator_name"] == "Sample Enumerator" and identity["data_collection_date"] == "2026-12-16"
    personal = only(sections["farmer_personal_details"])
    assert (personal["first_name"], personal["middle_name"], personal["last_name"]) == ("Sample", "First", "Farmer")
    assert personal["first_name_amharic"] == "ሰላም" and personal["grandfather_name_amharic"] == "አያት"
    assert "first_name_local" not in personal
    assert (personal["mother_tongue"], personal["local_language"]) == ("Afaan Oromoo", "Amharic")
    assert personal["gender"] == "Male" and personal["birth_date"] == "1980-02-03"
    assert personal["knows_exact_birth_date"] is True and personal["has_personal_phone"] is True
    assert (personal["marital_status"], personal["farming_type"]) == ("married", "mixed_farming")
    assert [(p["phone_type"], p["phone_number"], p["is_primary"]) for p in sections["farmer_phones"]] == [
        ("primary", "911000001", True), ("secondary", "922000001", False)]
    socio = only(sections["farmer_socio_economic_health"])
    assert socio["education_level"] == "read_write" and socio["is_psnp_user"] is False
    assert socio["income_sources"] == ["crop", "livestock", "gov_ngo", "other"]
    assert socio["source_of_income_other"] == "Sample trade"
    assert socio["commodities_past_two_years"] == ["maize", "wheat", "malt_barley", "enset"]
    assert socio["livestock_types_owned"] == ["cattle", "goat"]
    assert [socio[key] for key in ("family_size", "family_male_members", "family_female_members",
                                   "family_children")] == [4, 2, 2, 2]


def test_the_location_is_master_data_codes_and_the_pin_is_kept():
    location = only(intake_sections(load("fan"))["farmer_location"])
    hierarchy = json.loads(location["geo_code_hierarchy_json"])["hierarchy"]
    assert [(h["level_mnemonic"], h["level_value_id"]) for h in hierarchy] == [
        ("REGION", "ET14"), ("ZONE", "ET1401"), ("WOREDA", "140101"), ("KEBELE", "140101101001")]
    assert location["geo_lowest_level_value_id"] == "140101101001"
    assert (location["latitude"], location["longitude"], location["altitude"], location["accuracy"]) == (
        9.03, 38.74, 2355.0, 4.5)


def test_lands_keep_the_ownership_the_kebele_and_the_certificate():
    lands = intake_sections(load("fan"))["farmer_lands"]
    assert [(land["land_ownership_type"], land["land_size"], land["unit"]) for land in lands] == [
        ("owner", 1.5, "HECTARE"), ("crop_share", 0.5, "HECTARE")]
    assert lands[0]["land_id"] == "LAND-1" and lands[0]["certificate_storage_id"] == "certificate-1.jpg"
    assert lands[0]["land_kebele"] == "140101101001"
    # A kebele the form's list did not have is kept as typed.
    assert lands[1]["other_land_kebele"] == "Sample Kebele" and "land_kebele" not in lands[1] and "land_id" not in lands[1]


def test_groups_the_form_never_asks_make_no_rows():
    sections = intake_sections(load("fan"))
    for section in ("farmer_crops_intake", "farmer_farm_inputs_intake", "farmer_livestock_intake"):
        assert sections[section] == [], section


def test_a_farmer_with_a_rid_and_places_the_lists_did_not_have():
    sections = intake_sections(load("rid"))
    identity = only(sections["farmer_identity"])
    assert identity["rid"] == "12345678901234567890123456789" and identity["has_national_id"] is False
    assert "foundational_id" not in identity
    location = only(sections["farmer_location"])
    hierarchy = json.loads(location["geo_code_hierarchy_json"])["hierarchy"]
    assert [h["level_value_id"] for h in hierarchy] == ["ET04", "ET0408", "ET0408_OTHER_WOREDA", "ET0408_OTHER_WOREDA_OTHER_KEBELE"]
    assert location["geo_lowest_level_value_id"] == "ET0408_OTHER_WOREDA_OTHER_KEBELE"
    assert (location["other_woreda"], location["other_kebele"]) == ("Sample Woreda", "Sample Kebele")
    assert (location["latitude"], location["longitude"]) == (9.03, 38.74)
    personal = only(sections["farmer_personal_details"])
    assert (personal["mother_tongue"], personal["other_language"]) == ("Other", "Sample Tongue")
    assert (personal["local_language"], personal["other_local_language"]) == ("Other", "Sample Local")
    assert (personal["first_name_local"], personal["middle_name_local"], personal["last_name_local"]) == (
        "Alpha", "Beta", "Gamma")
    assert "first_name_amharic" not in personal
    assert personal["knows_exact_birth_date"] is False and personal["estimated_age"] == "43"
    assert [(p["phone_type"], p["phone_number"], p["is_own_phone"]) for p in sections["farmer_phones"]] == [
        ("other", "933000001", False)]
    assert only(sections["farmer_socio_economic_health"])["livestock_types_owned"] == ["cattle", "goat"]


def test_a_head_and_an_other_farmer_are_listed_in_the_household_and_the_other_farmer_has_an_intake():
    submission = load("fan")
    sections = intake_sections(submission)
    household = only(sections["household_information"])
    assert household["household_head"] == "Sample First Farmer" and household["other_farmer_in_household"] is True
    assert household["size_of_group"] == 4 and household["other_land_owner"] is True
    members = sections["hh_members"]
    assert [(m["first_name"], m["middle_name"], m["is_head"], m["relationship_to_the_head"]) for m in members] == [
        ("Sample", "First", True, "Head"), ("Sample", "Second", False, "Wife - Head"),
        ("Sample", "Third", False, "Son")]
    assert members[1]["odk_member_id"] == "SMP-2026-0002"
    assert members[1]["certificate_storage_id"] == "member-certificate.jpg"
    assert members[2]["birth_date"] == "2001-04-05" and members[2]["first_name_local"] == "Alpha"
    first, second = additional_farmers(submission)
    assert first["meta"]["instanceID"].endswith("#farmer-1") and second["meta"]["instanceID"].endswith("#farmer-2")


def test_an_other_farmer_with_a_fin_reaches_the_same_fields_as_the_main_farmer():
    sections = intake_sections(additional_farmers(load("fan"))[0])
    identity = only(sections["farmer_identity"])
    assert identity["fin"] == "123456789012" and "foundational_id" not in identity
    assert identity["odk_farmer_id"] == "SMP-2026-0002"
    # How the farmer is related to the head, as the form's own question answered it.
    assert only(sections["farmer_household_lookup"]) == {"is_household_head": False, "relationship_to_head": "Wife - Head"}
    personal = only(sections["farmer_personal_details"])
    assert (personal["first_name"], personal["middle_name"], personal["gender"]) == ("Sample", "Second", "Female")
    assert (personal["mother_tongue"], personal["local_language"]) == ("Afaan Oromoo", "Amharic")
    assert personal["first_name_amharic"] == "ሰላም" and personal["estimated_age"] == "41"
    assert only(sections["farmer_phones"])["phone_number"] == "911000002"
    assert only(sections["farmer_consent"]) == {"consent_form": True}
    assert only(sections["farmer_socio_economic_health"])["is_psnp_user"] is False
    land = only(sections["farmer_lands"])
    assert land["land_ownership_type"] == "tenant" and land["certificate_storage_id"] == "member-certificate.jpg"
    assert land["other_land_kebele"] == "Sample Kebele" and "land_kebele" not in land
    hierarchy = json.loads(only(sections["farmer_location"])["geo_code_hierarchy_json"])["hierarchy"]
    assert hierarchy[-1]["level_value_id"] == "140101101001"


def test_an_other_farmer_with_a_rid_a_local_language_and_two_phones():
    sections = intake_sections(additional_farmers(load("fan"))[1])
    identity = only(sections["farmer_identity"])
    assert identity["rid"] == "12345678901234567890123456789" and identity["has_national_id"] is False
    personal = only(sections["farmer_personal_details"])
    assert (personal["first_name_local"], personal["middle_name_local"], personal["last_name_local"]) == (
        "Alpha", "Beta", "Gamma")
    assert personal["local_language"] == "Gedeo" and personal["birth_date"] == "2001-04-05"
    assert [(p["phone_type"], p["phone_number"]) for p in sections["farmer_phones"]] == [
        ("secondary", "944000002"), ("other", "933000002")]
    socio = only(sections["farmer_socio_economic_health"])
    assert socio["income_sources"] == ["crop", "other"] and socio["source_of_income_other"] == "Sample trade"
    assert only(sections["farmer_lands"])["land_id"] == "LAND-3"


def test_a_farmer_joining_a_registered_head_names_the_relationship():
    submission = load("registered_head")
    submission["matched_household_id"] = "household-uuid"  # set by the enricher from the head's ODK Farmer ID
    lookup = only(intake_sections(submission)["farmer_household_lookup"])
    assert lookup == {"is_household_head": False, "link_internal_record_id": "household-uuid",
                      "relationship_to_head": "Wife - Head"}


def test_a_head_names_a_registered_farmer_of_the_household():
    submission = load("registered_member")
    # Set by the enricher from the farmer's ODK Farmer ID.
    submission["registered_member"] = {"first_name": "Sample", "middle_name": "Registered", "last_name": "Farmer",
                                       "gender": "Female", "odk_member_id": "SMP-2026-0901"}
    members = intake_sections(submission)["hh_members"]
    assert [(m["is_head"], m["relationship_to_the_head"]) for m in members] == [(True, "Head"), (False, "Wife - Head")]
    assert members[1]["odk_member_id"] == "SMP-2026-0901"


def household(name="household"):
    return json.loads((FIXTURES / f"odk_2_4_4_{name}_submission.json").read_text(encoding="utf-8"))


def test_a_head_with_two_other_farmers_lists_both_with_their_odk_member_ids():
    sections = intake_sections(household())
    assert [(m["first_name"], m["middle_name"], m["is_head"], m["relationship_to_the_head"], m.get("odk_member_id"))
            for m in sections["hh_members"]] == [
        ("Sample", "First", True, "Head", None), ("Sample", "Second", False, "Wife - Head", "SMP-2026-0302"),
        ("Sample", "Third", False, "Son", "SMP-2026-0303")]
    assert only(sections["household_information"])["other_farmer_in_household"] is True
    assert only(sections["farmer_identity"])["odk_farmer_id"] == "SMP-2026-0301"


def test_each_other_farmer_keeps_every_answered_field_and_no_value_is_invented():
    first, second = [intake_sections(farmer) for farmer in additional_farmers(household())]
    # A FIN is kept as the farmer's FIN, with no Fayda ID (FAN) made from it.
    identity = only(first["farmer_identity"])
    assert identity["fin"] == "123456789012" and "foundational_id" not in identity
    assert identity["odk_farmer_id"] == "SMP-2026-0302" and identity["import_source"] == "ODK"
    lookup = only(first["farmer_household_lookup"])
    assert lookup == {"is_household_head": False, "relationship_to_head": "Wife - Head"}
    personal = only(first["farmer_personal_details"])
    assert (personal["first_name_local"], personal["middle_name_local"], personal["last_name_local"]) == (
        "Own", "Language", "Names")
    assert personal["marital_status"] == "married"
    assert only(first["farmer_socio_economic_health"])["education_level"] == "basic"
    assert only(first["farmer_phones"])["phone_number"] == "911000002"
    assert only(first["farmer_lands"])["other_land_kebele"] == "Sample Kebele"
    # The form does not ask the other farmer's crops, membership, livestock or inputs, and their map pin is
    # the head's: none of them is made up.
    for name in ("farmer_crops_intake", "farmer_livestock_intake", "farmer_farm_inputs_intake"):
        assert first[name] == [] and second[name] == []
    assert "commodities_past_two_years" not in only(first["farmer_socio_economic_health"])
    assert "latitude" not in only(first["farmer_location"])
    # A farmer who left marital status and education unanswered has neither.
    assert "marital_status" not in only(second["farmer_personal_details"])
    assert "education_level" not in only(second["farmer_socio_economic_health"])
    assert only(second["farmer_identity"])["rid"] == "12345678901234567890123456789"
    assert only(second["farmer_household_lookup"])["relationship_to_head"] == "Son"
    assert only(second["farmer_personal_details"])["first_name_local"] == "Alpha"


def test_an_other_farmer_who_is_a_wife_by_the_form_keeps_the_relationship_whatever_the_gender():
    # New Dev scenario 3 answered "Wife" for a male other farmer: the answer is kept as the pack's code.
    submission = household()
    row = submission["other_farmers_in_hh"]["other_farmers_repeat"][0]
    row["hh_member_basic_info"]["hh_member_personal_info"]["hh_member_gender"] = "male"
    farmer = additional_farmers(submission)[0]
    assert only(intake_sections(farmer)["farmer_household_lookup"])["relationship_to_head"] == "Wife - Head"
    assert intake_sections(submission)["hh_members"][1]["relationship_to_the_head"] == "Wife - Head"
