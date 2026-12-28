"""Gen1 parity for the ODK form's additional farmers, family counts and member link."""
from openg2p_registry_farmer_extension.odk.members import additional_farmers
from openg2p_registry_farmer_extension.odk.transform import intake_sections


def submission(**changes):
    data = {
        "meta": {"instanceID": "uuid:main"},
        "survey_metadata": {"enumerator_name": "Collector"},
        "consent_form_section": {"consent_form": "agree"},
        "basic_info": {
            "personal_info": {"first_name_english": "Abebe", "father_name_english": "Kebede",
                              "grandfather_name_english": "Alemu", "gender": "male"},
            "locale_info": {"language": "Amharic", "other_language": "head only", "region_code": "ET01",
                            "zone_code": "ET0101", "woreda_code": "ET010101", "kebele_code": "ET01010101"},
        },
        "household_questions": {"household_head": "yes"},
        "other_farmers_in_hh": {
            "other_farmers_in_hh_section": {"additional_farmers": "yes", "other_farmer_information": "yes"},
            "other_farmers_repeat": [{
                "hh_member_national_id_section": {"hh_member_national_id": "yes",
                                                  "hh_member_national_uid": "2026121300070334"},
                "hh_member_basic_info": {
                    "hh_member_locale_info": {"hh_member_language": "Afaan Oromoo"},
                    "hh_member_personal_info": {
                        "hh_member_first_name_english": "Chaltu", "hh_member_father_name_english": "Tola",
                        "hh_member_grandfather_name_english": "Bekele", "hh_member_gender": "female",
                        "hh_member_relationship": "Wife", "hh_member_primary_phone_number": "+251911000002",
                        "hh_member_farming_type": "crop_farming"}},
                "hh_member_socio_economic_data": {"hh_member_marital_status": "married",
                                                  "hh_member_is_psnp_user": "yes"},
                "hh_member_membership": {"hh_member_primary_cooperative": "yes",
                                         "hh_member_name_of_primary_cooperative": "other",
                                         "hh_member_other_primary_cooperative": "Own Coop"},
                "hh_member_land_info": {"hh_member_land_info_repeat": [{
                    "hh_member_land_id": "PLOT-9", "hh_member_land_ownership": "owner",
                    "hh_member_total_land_area": "1.5", "hh_member_land_kebele": "other",
                    "hh_memeber_other_land_kebele": "Typed Kebele"}]},
                "hh_member_crop_information": {
                    "hh_member_crop_details": [{"hh_member_crop_name": "wheat"}],
                    "hh_member_crop_water_source": "rain_fed"},
                "hh_member_livestock_info": {
                    "hh_member_livestock_repeat": [{"hh_member_animal": "cattle", "hh_member_num_animals": "3"}]},
                "hh_member_access_to_finance": {"hh_member_finance_access": "yes"},
                "hh_member_reference_id_section": {"hh_memeber_farmer_reference_id": "CHTOBE123"},
            }],
        },
    }
    data.update(changes)
    return data


def test_each_additional_farmer_is_a_submission_of_their_own():
    [member] = additional_farmers(submission())
    assert member["meta"]["instanceID"] == "uuid:main#farmer-1"
    sections = intake_sections(member)
    identity = sections["farmer_identity"][0]
    assert identity["foundational_id"] == "2026121300070334"
    assert identity["odk_farmer_id"] == "CHTOBE123"
    assert identity["odk_instance_id"] == "uuid:main#farmer-1"
    assert identity["enumerator_name"] == "Collector"
    # The form asks the consent once, at its start, for everyone it registers.
    assert sections["farmer_consent"][0]["consent_form"] is True
    person = sections["farmer_personal_details"][0]
    assert (person["first_name"], person["middle_name"], person["last_name"]) == ("Chaltu", "Tola", "Bekele")
    assert person["marital_status"] and person["farming_type"]
    assert "other_language" not in person
    assert sections["farmer_location"][0]["geo_lowest_level_value_id"] == "ET01010101"
    assert sections["farmer_phones"][0]["phone_number"] == "911000002"
    assert sections["farmer_socio_economic_health"][0]["is_psnp_user"] is True
    assert sections["farmer_membership"][0]["other_primary_cooperative"] == "Own Coop"
    land = sections["farmer_lands"][0]
    assert (land["land_id"], land["land_size"], land["other_land_kebele"]) == ("PLOT-9", 1.5, "Typed Kebele")
    assert sections["farmer_crops_intake"][0]["commodity"] == "wheat"
    assert sections["farmer_farm_inputs_intake"][0]["water_sources"]  # asked once, beside the crops
    assert sections["farmer_livestock_intake"][0]["head_count"] == 3
    assert sections["farmer_farm_inputs_intake"][0]["access_to_finance"] is True
    # Not a head: no second household is made for them.
    assert sections["farmer_household_lookup"][0]["is_household_head"] is False
    assert sections["household_information"] == [] and sections["hh_members"] == []


def test_no_additional_farmer_without_the_forms_yes():
    data = submission()
    data["other_farmers_in_hh"]["other_farmers_in_hh_section"]["other_farmer_information"] = "no"
    assert additional_farmers(data) == []
    assert additional_farmers({"meta": {"instanceID": "uuid:x"}}) == []


def test_family_counts_are_kept_as_entered_when_they_hold_the_listed_members():
    data = submission(socio_economic_data={"size_of_family": "6", "number_of_males_in_family": "4",
                      "number_of_females_in_family": "2", "number_of_children_in_family": "3"})
    household = intake_sections(data)["household_information"][0]
    assert (household["size_of_group"], household["number_of_male_members"],
            household["number_of_female_members"], household["number_of_children"]) == (6, 4, 2, 3)


def test_family_counts_smaller_than_the_listed_members_are_counted_instead():
    data = submission(socio_economic_data={"size_of_family": "1", "number_of_males_in_family": "1",
                      "number_of_females_in_family": "0"})
    household = intake_sections(data)["household_information"][0]
    assert (household["size_of_group"], household["number_of_male_members"],
            household["number_of_female_members"]) == (2, 1, 1)


def test_a_registered_farmer_the_head_names_is_listed_as_a_member():
    data = submission(registered_member={"first_name": "Lemma", "middle_name": "Abebe", "last_name": "Kebede",
                      "gender": "male", "birth_date": "2001-05-04", "odk_member_id": "LEABKE1"})
    data["household_questions"]["relationship_to_head"] = "Son"
    sections = intake_sections(data)
    row = sections["hh_members"][-1]
    assert row["first_name"] == "Lemma" and row["odk_member_id"] == "LEABKE1" and row["is_head"] is False
    assert row["relationship_to_the_head"]
    assert sections["household_information"][0]["size_of_group"] == 3


def test_a_member_farmer_id_is_looked_up_among_approved_farmers():
    from types import SimpleNamespace

    import pytest

    pytest.importorskip("openg2p_registry_core")
    from openg2p_registry_farmer_extension.odk.enricher import registered_member

    def session(*found):
        result = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: list(found)))
        return SimpleNamespace(execute=lambda statement: result)

    farmer = SimpleNamespace(first_name="Lemma", middle_name="Abebe", last_name="Kebede",
                             gender="male", birth_date=None)
    assert registered_member(session(farmer), "LEABKE1")["odk_member_id"] == "LEABKE1"
    assert registered_member(session(), "UNKNOWN") is None
    assert registered_member(session(farmer, farmer), "TWICE") is None
    assert registered_member(session(farmer), None) is None
