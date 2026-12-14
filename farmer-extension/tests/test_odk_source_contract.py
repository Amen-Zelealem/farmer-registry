"""Pure source-shaped ATI mapper regressions; no platform/database initialization."""
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1]/"src/openg2p_registry_farmer_extension/odk/transform.py"
SPEC = importlib.util.spec_from_file_location("source_mapper", PATH)
mapper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mapper)

def source():
    return {"basic_info":{"personal_info":{"first_name_english":"Fixture","father_name_english":"Head","grandfather_name_english":"Person","gender":"male","farming_type":"mixed_farming","email":"fixture@example.invalid"}},
        "household_questions":{"household_head":"yes"},
        "land_info":{"land_info_repeat":[{"land_id":"P1","oan_land_id":"owned-land"}]},
        "crop_information":{"crop_repeat":[{"crop_name":"food_barley","crop_season":"SEASON_BELG"}],"crop_water_source":"rainfall irrigation_ground"},
        "livestock_info":{"livestock_repeat":[{"animal":"cattle","num_animals":2}],"livestock_water_source":"well_water surface_water"},
        "agricultural_input":{"fertilizer_utilized":"yes","pesticide_utilized":"no"},
        "access_to_resource":{"machinery_access":"yes","type_of_machinery":"tractor combine_harvester planter harvester combiner multi_crop_trasher maize_sheller rice_polisher"},
        "access_to_finance":{"finance_access":"yes","finance":"loan insurance saving digital_banking"}}

class SourceMapperTests(unittest.TestCase):
    def test_a_farmer_with_only_a_secondary_or_other_number_has_a_primary_phone(self):
        for key, kind in (("other_phone_number", "other"), ("secondary_phone_number", "secondary")):
            data = source()
            data["basic_info"]["personal_info"][key] = "251915330917"
            phones = mapper.intake_sections(data)["farmer_phones"]
            self.assertEqual([(p["phone_type"], p["is_primary"]) for p in phones], [(kind, True)])

    def test_the_primary_number_stays_the_only_primary(self):
        data = source()
        personal = data["basic_info"]["personal_info"]
        personal.update(primary_phone_number="251911000001", secondary_phone_number="251911000002", other_phone_number="251911000003")
        phones = mapper.intake_sections(data)["farmer_phones"]
        self.assertEqual([p["is_primary"] for p in phones], [True, False, False])

    def test_the_live_forms_other_farmer_questions_are_kept(self):
        """Live form 2.4.6: know_birth_date, the socio crop_name and animal lists, relationship_with_head."""
        data = source()
        data["basic_info"]["personal_info"]["know_birth_date"] = "no"
        data["socio_economic_data"] = {"crop_name": "teff maize", "animal": "cattle goat"}
        data["household_questions"] = {"household_head": "no", "head_registered": "yes", "relationship_with_head": "Wife"}
        data["basic_info"]["personal_info"]["gender"] = "female"
        out = mapper.intake_sections(data)
        self.assertIs(out["farmer_personal_details"][0]["knows_exact_birth_date"], False)
        socio = out["farmer_socio_economic_health"][0]
        self.assertEqual((socio["commodities_past_two_years"], socio["livestock_types_owned"]), (["teff", "maize"], ["cattle", "goat"]))
        self.assertEqual(out["farmer_household_lookup"][0]["relationship_to_household_head"], "Wife - Head")
        plain = mapper.intake_sections(source())
        self.assertNotIn("knows_exact_birth_date", plain["farmer_personal_details"][0])
        self.assertNotIn("commodities_past_two_years", plain["farmer_socio_economic_health"][0])
        self.assertNotIn("relationship_to_household_head", plain["farmer_household_lookup"][0])

    def test_consent_agree_is_yes_and_no_answer_is_left_out(self):
        data = source()
        self.assertNotIn("consent_form", mapper.intake_sections(data)["farmer_consent"][0])
        data["consent_form_section"] = {"consent_form": "agree"}
        self.assertIs(mapper.intake_sections(data)["farmer_consent"][0]["consent_form"], True)

    def test_other_woreda_and_kebele_are_kept_as_typed(self):
        data = source()
        self.assertNotIn("other_woreda", mapper.intake_sections(data)["farmer_location"][0])
        data["basic_info"]["locale_info"] = {"woreda": "other", "other_woreda": "New Woreda",
                                             "kebele": "other", "other_kebele": "New Kebele"}
        row = mapper.intake_sections(data)["farmer_location"][0]
        self.assertEqual((row["other_woreda"], row["other_kebele"]), ("New Woreda", "New Kebele"))

    def test_a_primary_or_secondary_number_is_the_farmers_own_and_other_is_not(self):
        data = source()
        data["basic_info"]["personal_info"].update(primary_phone_number="251911000001",
            secondary_phone_number="251911000002", other_phone_number="251911000003")
        phones = mapper.intake_sections(data)["farmer_phones"]
        self.assertEqual([(p["phone_type"], p["is_own_phone"]) for p in phones],
                         [("primary", True), ("secondary", True), ("other", False)])

    def test_an_other_land_kebele_keeps_the_typed_name(self):
        for land, expected in (({"land_kebele": "Kebele 01"}, "Kebele 01"),
                               ({"land_kebele": "other", "other_land_kebele": " New Kebele "}, "New Kebele"),
                               ({"land_kebele": "other"}, "other"),
                               ({"land_kebele": "other", "other_land_kebele": "  "}, "other")):
            data = source()
            data["land_info"]["land_info_repeat"][0].update(land)
            self.assertEqual(mapper.intake_sections(data)["farmer_lands"][0]["land_kebele"], expected)

    def test_a_member_on_one_line_has_each_language_split_into_three_names_and_an_age(self):
        data = source()
        data["other_hh_members"] = {"other_hh_members_repeat": [{
            "other_member_name_english": "Almaz Kebede Tola", "other_member_name_amharic": "አልማዝ ከበደ ቶላ ጉታ",
            "other_member_name_other": "Almaaz", "member_age": "34", "member_gender": "female"}]}
        member = mapper.intake_sections(data)["hh_members"][-1]
        self.assertEqual((member["first_name_amharic"], member["father_name_amharic"], member["grandfather_name_amharic"]),
                         ("አልማዝ", "ከበደ", "ቶላ ጉታ"))
        self.assertEqual(member["first_name_local"], "Almaaz")
        self.assertNotIn("middle_name_local", member)
        self.assertEqual(member["estimated_age"], 34)

    def test_a_farmer_member_keeps_the_names_asked_apart(self):
        data = source()
        data["other_farmers_in_hh"] = {"other_farmers_repeat": [{"hh_member_basic_info": {"hh_member_personal_info": {
            "hh_member_first_name_english": "Bekele", "hh_member_father_name_english": "Abebe",
            "hh_member_grandfather_name_english": "Tola",
            "hh_member_first_name_amharic": "በቀለ", "hh_member_father_name_amharic": "አበበ",
            "hh_member_grandfather_name_amharic": "ቶላ",
            "hh_member_first_name_other": "Baqqalaa", "hh_member_father_name_other": "Abbabaa",
            "hh_member_grandfather_name_other": "Tolaa", "hh_member_age": "41.0"}}}]}
        member = mapper.intake_sections(data)["hh_members"][-1]
        self.assertEqual((member["first_name_amharic"], member["father_name_amharic"], member["grandfather_name_amharic"]),
                         ("በቀለ", "አበበ", "ቶላ"))
        self.assertEqual((member["first_name_local"], member["middle_name_local"], member["last_name_local"]),
                         ("Baqqalaa", "Abbabaa", "Tolaa"))
        self.assertEqual(member["estimated_age"], 41)

    def test_the_farmer_as_head_brings_their_other_names_and_age(self):
        data = source()
        data["basic_info"]["personal_info"].update(first_name_amharic="ፊክስቸር", age="50")
        head = mapper.intake_sections(data)["hh_members"][0]
        self.assertTrue(head["is_head"])
        self.assertEqual(head["first_name_amharic"], "ፊክስቸር")
        self.assertEqual(head["estimated_age"], 50)

    def test_an_age_that_is_not_a_number_is_left_out(self):
        self.assertIsNone(mapper.whole_number("about forty"))
        self.assertIsNone(mapper.whole_number(None))
        self.assertEqual(mapper.three_names(""), (None, None, None))

    def test_each_name_set_goes_to_its_own_column_and_is_never_copied(self):
        data = source()
        personal = data["basic_info"]["personal_info"]
        personal.update(first_name_amharic="ፊክስቸር", father_name_amharic="ሄድ", grandfather_name_amharic="ፐርሰን")
        row = mapper.intake_sections(data)["farmer_personal_details"][0]
        self.assertEqual(row["first_name"], "Fixture")
        self.assertEqual((row["first_name_amharic"], row["father_name_amharic"], row["grandfather_name_amharic"]),
                         ("ፊክስቸር", "ሄድ", "ፐርሰን"))
        self.assertNotIn("first_name_local", row)  # no *_other: column 2 stays empty
        personal.update(first_name_other="Fiksichar", father_name_other="Heed", grandfather_name_other="Persan")
        row = mapper.intake_sections(data)["farmer_personal_details"][0]
        self.assertEqual((row["first_name_local"], row["middle_name_local"], row["last_name_local"]),
                         ("Fiksichar", "Heed", "Persan"))
        self.assertEqual(row["first_name_amharic"], "ፊክስቸር")

    def test_the_farmers_language_is_the_local_language_the_names_are_in(self):
        for locale, spoken, mother in (({"language": "Afaan Oromoo", "local_language": "Tigrinya"}, "Tigrinya", "Afaan Oromoo"),
                                       ({"language": "Afaan Oromoo"}, "Afaan Oromoo", "Afaan Oromoo"),
                                       ({"local_language": "Amharic"}, "Amharic", None)):
            data = source()
            data["basic_info"]["locale_info"] = locale
            row = mapper.intake_sections(data)["farmer_personal_details"][0]
            self.assertEqual(row["language_spoken"], spoken)
            self.assertEqual(row.get("mother_tongue"), mother)

    def test_a_typed_other_language_is_kept(self):
        data = source()
        data["basic_info"]["locale_info"] = {"language": "other", "other_language": " Konso ",
                                             "local_language": "other", "other_local_language": "Dirasha"}
        row = mapper.intake_sections(data)["farmer_personal_details"][0]
        self.assertEqual((row["language_spoken"], row["mother_tongue"]), ("Other", "Other"))
        self.assertEqual((row["other_language"], row["other_local_language"]), ("Konso", "Dirasha"))

    def test_the_number_of_children_is_taken_when_it_fits_the_household(self):
        for answer, expected in (("0", 0), ("1", 1), ("5", None), ("", None)):
            data = source()
            data["socio_economic_data"] = {"number_of_children_in_family": answer}
            household = mapper.intake_sections(data)["household_information"][0]
            self.assertEqual(household.get("number_of_children"), expected)
            self.assertEqual(household["size_of_group"], 1)  # always the members entered

    def test_no_phone_adds_no_row(self):
        self.assertEqual(mapper.intake_sections(source())["farmer_phones"], [])

    def test_root_sibling_groups_keep_every_finance_machine_and_water_answer(self):
        result=mapper.intake_sections(source())
        row=result["farmer_farm_inputs_intake"][0]
        self.assertEqual(row["finance_access_types"],["loan","insurance","saving","digital_banking"])
        self.assertNotIn("finance_access_type",row)
        self.assertTrue(row["access_to_finance"])
        self.assertEqual(row["machinery_types"],["tractor","combine_harvester","planter","harvester","combiner","multi_crop_trasher","maize_sheller","rice_polisher"])
        self.assertEqual(row["water_sources"],["rainfall","irrigation_ground"])
        self.assertEqual(row["livestock_water_sources"],["well_water","surface_water"])
        self.assertTrue(row["fertilizer_use"])
        self.assertFalse(row["pesticide_use"])
        # The row belongs to the farmer (no parent link); its land is not recorded.
        self.assertNotIn("land_id",row)
        self.assertNotIn("link_internal_record_id",row)
        self.assertEqual(result["farmer_crops_intake"][0]["commodity"],"food_barley")

    def test_machinery_unknowns_do_not_collapse_and_crop_codes_stay_distinct(self):
        self.assertEqual(mapper.codes("standaloneharvester maize_sheller multi_crop_trasher",mapper.MACHINERY),["STANDALONEHARVESTER","maize_sheller","multi_crop_trasher"])
        self.assertEqual([mapper.code(x,mapper.CROPS,"CROP_") for x in ["food_barley","tea","cumin"]],["food_barley","tea","cumin"])

    def test_multiple_lands_are_not_silently_attached_to_first(self):
        value=source();value["land_info"]["land_info_repeat"].append({"land_id":"P2","oan_land_id":"second"})
        result=mapper.intake_sections(value)
        for section in ("farmer_crops_intake","farmer_livestock_intake","farmer_farm_inputs_intake"):
            self.assertNotIn("land_id",result[section][0])
            self.assertNotIn("link_internal_record_id",result[section][0])

    def test_actual_member_reference_and_nested_certificate_are_retained(self):
        value=source();value["other_farmers_in_hh"]={"other_farmers_in_hh_section":{"additional_farmers":"yes"},"other_farmers_repeat":[{
            "hh_member_basic_info":{"hh_member_personal_info":{"hh_member_first_name_english":"Other","hh_member_father_name_english":"Fixture","hh_member_grandfather_name_english":"Person","hh_member_gender":"female","hh_member_relationship":"Wife"}},
            "hh_member_reference_id_section":{"hh_memeber_farmer_reference_id":"ODK-MEMBER"},
            "hh_member_land_info":{"hh_member_land_info_repeat":[{"hh_member_land_certificate":"stored-certificate"}]}}]}
        result=mapper.intake_sections(value)
        self.assertTrue(result["household_information"][0]["other_farmer_in_household"])
        self.assertEqual(result["hh_members"][1]["odk_member_id"],"ODK-MEMBER")
        self.assertEqual(result["hh_members"][1]["certificate_storage_id"],"stored-certificate")
        # This is a member summary, not another Farmer submission.
        self.assertEqual(len(result["farmer_identity"]),1)

    def test_explicit_other_membership_names_and_farmer_fields(self):
        value=source();value["membership"]={"name_of_primary_cooperative":"other","other_primary_cooperative":"Source cooperative","name_of_union":"other","other_coop_union":"Source union"}
        result=mapper.intake_sections(value)
        row=result["farmer_membership"][0]
        self.assertEqual(row["primary_cooperative_name"],"Source cooperative")
        self.assertEqual(row["cooperative_union_name"],"Source union")
        row=result["farmer_personal_details"][0]
        self.assertEqual(row["farming_type"],"mixed_farming")
        self.assertEqual(row["emails"],[{"address":"fixture@example.invalid","is_primary":True}])

    def test_mapping_does_not_mutate_source(self):
        from copy import deepcopy
        value=source();value["land_info"]["land_info_repeat"][0]["crop_information"]={"crop_repeat":[{"crop_name":"tea"}]}
        before=deepcopy(value)
        mapper.intake_sections(value)
        self.assertEqual(value,before)
