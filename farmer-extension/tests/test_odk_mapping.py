"""ODK attachment/identity/land mapping against the native form contract."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from jinja2 import Environment, StrictUndefined
from openg2p_registry_farmer_extension.odk import enricher
from openg2p_registry_farmer_extension.odk.transform import SECTIONS, intake_sections

ROOT = Path(__file__).resolve().parents[1]


def example():
    return {"basic_info":{"personal_info":{"first_name_english":"Test", "father_name_english":"Head",
        "grandfather_name_english":"Person", "gender":"male", "date_of_birth":"1980-01-02",
        "primary_phone_number":"+251911000001", "farming_type":"crop_farming"},
        "locale_info":{"language":"Afaan Oromoo", "region_code":"ET01", "zone_code":"ET0101",
            "woreda_code":"ET010101", "kebele_code":"ET01010102"}},
        "household_questions":{"household_head":"yes"},
        "socio_economic_data":{"education_level":"read_write", "income_source":"crop"},
        "national_id_section":{"national_fin":"001234567890", "identity_document_type":"FAYDA",
            "identity_document":"stored-identity-document"},
        "land_info":{"land_info_repeat":[{"land_id":"PLOT-1", "oan_land_id":"land-uuid-1",
            "land_ownership":"owner", "total_land_area":1.5}]},
        "crop_information":{"crop_repeat":[{"crop_name_rep":"wheat", "crop_season":"meher"}]},
        "other_hh_members":{"other_hh_members_repeat":[{"name":"Test Spouse Person",
            "member_gender":"female", "household_relationship":"Wife"}]}}


def test_prepared_sections_render_as_native_json_with_mds_codes_and_exact_roster():
    sections = intake_sections(example())
    template = Environment(undefined=StrictUndefined).from_string((ROOT/"src/openg2p_registry_farmer_extension/templates/odk_to_farmer_intake.j2").read_text())
    assert json.loads(template.render(expanded={"oan_intake_sections":sections})) == sections
    assert set(sections) == set(SECTIONS) and len(SECTIONS) == 15
    assert sections['farmer_identity'][0]['fin'] == '001234567890'  # a FIN: the Fayda ID takes the FAN only
    assert sections['farmer_phones'][0]['country_code'] == 'ET'
    assert sections['farmer_phones'][0]['phone_number'] == '911000001'
    assert sections['farmer_personal_details'][0]['language_spoken'] == 'Afaan Oromoo'
    socio = sections['farmer_socio_economic_health'][0]
    assert socio['education_level'] == 'read_write'
    assert socio['source_of_income'] == 'crop'
    household = sections['household_information'][0]
    assert household['size_of_group'] == 2
    assert household['number_of_male_members'] == household['number_of_female_members'] == 1
    assert sections['hh_members'][0]['is_head'] is True
    assert sections['hh_members'][1]['relationship_to_the_head'] == 'Wife - Head'
    loc = sections['farmer_location'][0]
    assert loc['geo_lowest_level_value_id'] == 'ET01010102'
    assert len(json.loads(loc['geo_code_hierarchy_json'])['hierarchy']) == 4
    crop = sections['farmer_crops_intake'][0]
    assert crop['commodity'] == 'wheat' and crop['season'] == 'SEASON_MEHER'
    # The crop belongs to the farmer (no parent link); its land is not recorded.
    assert 'land_id' not in crop and 'link_internal_record_id' not in crop
    assert sections['farmer_documents'][0]['oan_documents'] == {'farmer_documents':{'identity_document_1':'stored-identity-document'}}


def test_the_fayda_id_and_the_rid_are_stored_without_spaces():
    """Partners search them with an exact match (the partner API's UIN and RID types)."""
    data = example()
    data["national_id_section"].update({"national_fin": " 0012 3456 7890 ", "national_rid": "1234 5678 9012 3456 7890 1234 56789"})
    identity = intake_sections(data)["farmer_identity"][0]
    assert identity["fin"] == "001234567890" and "foundational_id" not in identity
    assert identity["rid"] == "12345678901234567890123456789"
    data["national_id_section"]["national_rid"] = "   "
    assert "rid" not in intake_sections(data)["farmer_identity"][0]


def test_multiple_lands_never_guess_the_land_and_never_refuse_the_row():
    data=example()
    data['land_info']['land_info_repeat'].append({'land_id':'PLOT-2','oan_land_id':'land-uuid-2'})
    crop=intake_sections(data)['farmer_crops_intake'][0]
    assert 'land_id' not in crop and crop['commodity']=='wheat'


def test_legacy_numeric_geography_is_not_invented_and_existing_household_is_not_recreated():
    data=example();data['basic_info']['locale_info']={'region':'4','woreda':'40801'}
    data['matched_household_id']='approved-household'
    result=intake_sections(data)
    assert result['farmer_location']==[{}]
    assert result['household_information']==[] and result['hh_members']==[]
    assert result['farmer_household_lookup'][0]['link_internal_record_id']=='approved-household'


def test_enricher_replaces_every_embedded_file_and_leaves_commit_to_worker():
    data=example();data['national_id_section']['identity_document']={"__type":"File","data":"AA=="}
    data['farmer_photo_section']={'farmer_photo':{"__type":"File","data":"AQ=="}}
    data['land_info']['land_info_repeat'][0]['land_certificate']={"__type":"File","data":"Ag=="}
    session=MagicMock()
    with patch.object(enricher,'store_file',side_effect=['document-1','document-2','document-3']) as store:
        result=enricher.OdkToFarmerIntakeEnricher().enrich(data,session)
    assert store.call_count==3
    assert '__type' not in json.dumps(result)
    assert result['land_info']['land_info_repeat'][0]['oan_land_id']!='land-uuid-1'
    session.commit.assert_not_called()
    assert data['national_id_section']['identity_document']['__type']=='File'


def test_registered_head_lookup_is_unique_and_does_not_create_new_household():
    data=example();data['household_questions'].update(household_head='no',head_registered='yes',member_reference_id='ODK-HEAD')
    session=MagicMock();session.execute.return_value.scalars.return_value.all.return_value=[SimpleNamespace(link_internal_record_id='household-1')]
    result=enricher.OdkToFarmerIntakeEnricher().enrich(data,session)
    assert result['oan_intake_sections']['farmer_household_lookup'][0]['link_internal_record_id']=='household-1'
    assert result['oan_intake_sections']['household_information']==[]
    session.execute.return_value.scalars.return_value.all.return_value=[]
    with pytest.raises(ValueError,match='one approved registered head'):
        enricher.OdkToFarmerIntakeEnricher().enrich(data,session)


def test_empty_file_is_rejected_before_storage():
    with pytest.raises(ValueError,match='empty file'):
        enricher.store_file({'data':''},MagicMock(),'system')


def test_real_form_land_nested_repeats_are_kept_without_a_land():
    data=example();data.pop('crop_information')
    first=data['land_info']['land_info_repeat'][0]
    first['crop_information']={'crop_repeat':[{'crop_name':'maize','crop_season':'SEASON_BELG'}]}
    first['agricultural_input']={'fertilizer_utilized':'yes'}
    second={'land_id':'PLOT-2','oan_land_id':'land-uuid-2',
        'livestock_info':{'livestock_repeat':[{'animal':'cattle','num_animals':3}]}}
    data['land_info']['land_info_repeat'].append(second)
    result=intake_sections(data)
    for section in ('farmer_crops_intake','farmer_farm_inputs_intake','farmer_livestock_intake'):
        assert 'land_id' not in result[section][0]
        assert 'link_internal_record_id' not in result[section][0]
    assert result['farmer_crops_intake'][0]['commodity']=='maize'
    assert result['farmer_livestock_intake'][0]['livestock_type']=='cattle'
    assert result['farmer_farm_inputs_intake'][0]['fertilizer_use'] is True


def test_partner_payload_cannot_supply_trusted_household_or_prepared_sections():
    data=example();data['matched_household_id']='injected-household';data['oan_intake_sections']={'injected':[{}]}
    result=enricher.OdkToFarmerIntakeEnricher().enrich(data,MagicMock())
    assert result.get('matched_household_id') is None
    assert 'injected' not in result['oan_intake_sections']
    assert result['oan_intake_sections']['household_information'][0]['size_of_group']==2


def test_multi_answer_questions_keep_every_value_and_each_land_parent():
    data = example()
    data['socio_economic_data'].update(income_source='crop livestock other', other_income_source='Weaving')
    land = data['land_info']['land_info_repeat'][0]
    land['crop_information'] = {'crop_repeat': [{'crop_name':'maize','crop_water_source':'rainfall irrigation_surface'}]}
    land['livestock_info'] = {'livestock_repeat': [{'animal':'cattle','num_animals':2,'livestock_water_source':'well_water surface_water'}]}
    land['agricultural_input'] = {'crop_water_source':'rainfall irrigation_ground'}
    land['access_to_resource'] = {'machinery_access':'yes','type_of_machinery':'tractor combine_harvester'}
    land['access_to_finance'] = {'finance_access':'yes','finance_access_type':'loan insurance'}
    data.pop('crop_information')
    mapped = intake_sections(data)
    socio = mapped['farmer_socio_economic_health'][0]
    assert socio['income_sources'] == ['crop','livestock','other']
    assert 'source_of_income' not in socio
    assert socio['source_of_income_other'] == 'Weaving'
    inputs = mapped['farmer_farm_inputs_intake'][0]
    assert inputs['machinery_types'] == ['tractor','combine_harvester']
    assert 'machinery_type' not in inputs
    assert inputs['finance_access_types'] == ['loan','insurance']
    assert inputs['water_sources'] == ['rainfall','irrigation_ground']
    assert mapped['farmer_crops_intake'][0]['water_sources'] == ['rainfall','irrigation_surface']
    assert mapped['farmer_livestock_intake'][0]['water_sources'] == ['well_water','surface_water']


def test_native_schema_accepts_multi_answer_fields_and_native_validator_checks_each_code():
    import asyncio
    from openg2p_registry_core.errors import G2PRegistryException
    from openg2p_registry_core.services.g2p_attribute_value_validator import G2PAttributeValueValidator
    from openg2p_registry_farmer_extension.register_domain import schemas, models

    class CodedLists(G2PAttributeValueValidator):
        @property
        def enabled(self):
            return True

        async def _load(self):
            return {'FARM_MACHINERY': {'MACH_TRACTOR','MACH_COMBINE'}}

    field = schemas.G2PIntakeFormSchemaFarmInputs.model_fields['machinery_types']
    from pydantic import TypeAdapter
    assert TypeAdapter(field.annotation).validate_python(['MACH_TRACTOR','MACH_COMBINE']) == ['MACH_TRACTOR','MACH_COMBINE']
    with pytest.raises(ValueError):
        TypeAdapter(field.annotation).validate_python('MACH_TRACTOR MACH_COMBINE')
    for prefix in ('G2PRegister','G2PRegisterHistory','G2PIntakeForm'):
        assert 'machinery_types' in getattr(models,prefix+'FarmInputs').__table__.c
    validator = CodedLists()
    asyncio.run(validator.validate_records([{'machinery_types':['MACH_TRACTOR','MACH_COMBINE']}],field_map={'machinery_types':'FARM_MACHINERY'}))
    with pytest.raises(G2PRegistryException,match='RICE_POLISHER'):
        asyncio.run(validator.validate_records([{'machinery_types':['MACH_TRACTOR','RICE_POLISHER']}],field_map={'machinery_types':'FARM_MACHINERY'}))


def test_distinct_machinery_answers_are_not_guessed_into_one_broader_category():
    data=example()
    data['land_info']['land_info_repeat'][0]['agricultural_input']={
        'type_of_machinery':'maize_sheller multi_crop_trasher rice_polisher harvester combiner'}
    row=intake_sections(data)['farmer_farm_inputs_intake'][0]
    assert row['machinery_types']==['maize_sheller','multi_crop_trasher','rice_polisher','harvester','combiner']
    assert 'machinery_type' not in row


def test_transform_sets_email_and_emails_together():
    data = example()
    data["basic_info"]["personal_info"]["email"] = " odk@example.org "
    person = intake_sections(data)["farmer_personal_details"][0]
    assert person["email"] == "odk@example.org"
    assert person["emails"] == [{"address": "odk@example.org", "is_primary": True}]
    plain = intake_sections(example())["farmer_personal_details"][0]
    assert "email" not in plain and "emails" not in plain


def test_a_bad_odk_email_is_left_out_and_the_personal_details_kept():
    data = example()
    data["basic_info"]["personal_info"]["email"] = "odk@@example"
    person = intake_sections(data)["farmer_personal_details"][0]
    assert "email" not in person and "emails" not in person
    assert person["first_name"] and person["gender"]


def test_a_resent_odk_submission_is_refused_and_names_the_intake_that_holds_it():
    data = example()
    data['meta'] = {'instanceID': 'uuid:5b1e-resent'}
    session = MagicMock()
    session.execute.return_value.scalar.return_value = '2026NOV17-12345ABCDE'
    with pytest.raises(ValueError, match='already received as 2026NOV17-12345ABCDE'):
        enricher.OdkToFarmerIntakeEnricher().enrich(data, session)
    session.execute.return_value.scalar.return_value = None
    assert enricher.OdkToFarmerIntakeEnricher().enrich(data, session)['oan_intake_sections']


def test_a_submission_without_an_instance_id_is_not_looked_up():
    assert enricher.instance_id({}) is None
    assert enricher.instance_id({'meta': {'instanceID': ' uuid:1 '}}) == 'uuid:1'
    assert enricher.already_received(MagicMock(), None) is None


def test_the_fayda_id_takes_the_fan_and_a_fin_goes_to_fin():
    """The Fayda ID takes the 16-digit FAN; a 12-digit FIN is the farmer's fin."""
    data = example()
    data["national_id_section"] = {"national_fan": "1234 5678 9012 3456", "national_fin": "001234567890"}
    identity = intake_sections(data)["farmer_identity"][0]
    assert identity["foundational_id"] == "1234567890123456" and identity["fin"] == "001234567890"
    data["national_id_section"] = {"national_uid": "1234567890123456"}
    identity = intake_sections(data)["farmer_identity"][0]
    assert identity["foundational_id"] == "1234567890123456" and "fin" not in identity
    # A wrong length stays the Fayda ID, so the form's rule reports it.
    data["national_id_section"] = {"national_uid": "12345"}
    assert intake_sections(data)["farmer_identity"][0]["foundational_id"] == "12345"
