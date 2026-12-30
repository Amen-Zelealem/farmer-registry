"""The native "Import from file" menu for the Farmer intake form: its own file-import data model whose key paths,
pass-through pattern and Jinja template take one flat CSV or Excel row (docs/file-import.md). The ODK model is not
touched."""
import ast
import json
import re
from pathlib import Path

import pytest
from jinja2 import ChainableUndefined, Environment, Undefined
from jinja2.exceptions import UndefinedError

ROOT = Path(__file__).resolve().parents[1] / 'src' / 'openg2p_registry_farmer_extension'
REPO = Path(__file__).resolve().parents[2]
META = ROOT / 'meta_data'

REGISTER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd'
FORM = 'a1a4d25a-1cd4-4356-abac-8782382649'
CONFIG = 'eeb09070-dbde-56b4-b0a8-bb8acbb51c47'
MODEL = 'file_import_to_farmer_intake'
TEMPLATE = 'farmer_file_import_intake.j2'
SEED = ('data-models/data_models.sql', 'registry-inbound-message-rules/incoming_model_key_paths.sql',
        'registry-inbound-message-rules/incoming_model_semantic_patterns.sql',
        'register-metadata/g2p_registry_documents.sql', 'registry-inbound-message-rules/incoming_templates.sql')
REQUIRED = {'has_national_id', 'first_name', 'last_name', 'gender', 'is_household_head', 'is_psnp_user',
            'farming_type', 'marital_status', 'education_level', 'source_of_income', 'mother_tongue',
            'knows_exact_birth_date', 'consent_form'}
CONDITIONAL = {'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic', 'other_language',
               'other_farmer_in_household', 'household_size', 'number_of_male_members',
               'number_of_female_members', 'other_land_owner', 'fayda_id', 'land_size',
               'land_ownership_type', 'land_kebele', 'other_land_kebele'}
BASE = {'first_name': 'Sample', 'last_name': 'Farmer', 'gender': 'MALE', 'is_household_head': 'yes'}
SECTIONS = ("farmer_household_lookup", "farmer_identity", "farmer_personal_details", "farmer_consent", "farmer_phones",
            "farmer_socio_economic_health", "household_information", "hh_members", "farmer_location", "farmer_lands",
            "farmer_crops_intake", "farmer_livestock_intake", "farmer_membership")


def sql(folder, name):
    return (META / folder / name).read_text(encoding='utf-8')


def render(row, undefined=Undefined):
    text = (ROOT / 'templates' / TEMPLATE).read_text(encoding='utf-8')
    return json.loads(Environment(undefined=undefined).from_string(text).render(expanded=row))


def header():
    return (REPO / 'import-templates' / 'farmer_intake_import_template.csv').read_text(encoding='utf-8').splitlines()[0].split(',')


def intake_templates():
    documents = {doc_id: filename for doc_id, filename in re.findall(
        r"\('([^']+)','([^']+\.j2)','templates','[^']+'", sql('register-metadata', 'g2p_registry_documents.sql'))}
    models = {model: form_id for model, form_id in re.findall(
        r"\('(?:[^']+)','([^']+)','(?:[^']+)','([^']+)'", sql(
            'registry-inbound-message-rules', 'incoming_model_semantic_patterns.sql'))}
    tabs = {tab_id: form_id for tab_id, form_id in re.findall(
        r"\('([^']+)','([^']+)','[^']+',\d+\)", sql('register-metadata', 'g2p_intake_form_ui_tabs.sql'))}
    sections = {section_id: mnemonic for _, section_id, mnemonic in re.findall(
        r"\('([^']+)','([^']+)','[^']+',(?:TRUE|FALSE),'([^']+)'",
        sql('register-metadata', 'g2p_register_sections.sql'))}
    form_sections = {}
    for _, tab_id, section_id, _ in re.findall(
            r"\('([^']+)','([^']+)','([^']+)',\s*(\d+)\)",
            sql('register-metadata', 'g2p_intake_form_ui_tab_sections.sql')):
        if tab_id in tabs:
            form_sections.setdefault(tabs[tab_id], set()).add(sections[section_id])
    templates = re.findall(
        r"\('([^']+)','[^']+','([^']+)','([^']+)'", sql(
            'registry-inbound-message-rules', 'incoming_templates.sql'))
    return [(documents[doc_id], models[model]) for _, model, doc_id in templates
            if doc_id in documents and model in models and models[model] in form_sections]


@pytest.mark.parametrize('filename,form_id', intake_templates())
def test_intake_templates_send_only_sections_on_their_seeded_form(filename, form_id):
    section_mnemonics = {section_id: mnemonic for _, section_id, mnemonic in re.findall(
        r"\('([^']+)','([^']+)','[^']+',(?:TRUE|FALSE),'([^']+)'",
        sql('register-metadata', 'g2p_register_sections.sql'))}
    form_section_ids = set()
    tabs_sql = sql('register-metadata', 'g2p_intake_form_ui_tabs.sql')
    tab_ids = {tab for tab, form in re.findall(r"\('([^']+)','([^']+)'", tabs_sql) if form == form_id}
    for _, tab_id, section, _ in re.findall(
            r"\('([^']+)','([^']+)','([^']+)',\s*(\d+)\)",
            sql('register-metadata', 'g2p_intake_form_ui_tab_sections.sql')):
        if tab_id in tab_ids:
            form_section_ids.add(section)
    form_sections = {section_mnemonics[section] for section in form_section_ids}
    # What the ODK transform writes and the connectors may send, farm inputs and documents included: the
    # template has to leave out what this form does not have.
    transform = (ROOT / 'odk' / 'transform.py').read_text(encoding='utf-8')
    ingested = ast.literal_eval(re.search(r'^SECTIONS = (\(.*?\))$', transform, re.M | re.S).group(1))
    template = (ROOT / 'templates' / filename).read_text(encoding='utf-8')
    expanded = ({**BASE} if 'file_import' in filename else
                {'oan_intake_sections': {section: [] for section in ingested}})
    sent = json.loads(Environment().from_string(template).render(expanded=expanded))
    assert set(sent) <= form_sections, f'{filename} sends sections absent from form {form_id}'


def test_retired_photo_attachments_are_removed_for_upgraded_databases():
    retired = (ROOT / 'data_migrations' / '22_retired_rows.sql').read_text(encoding='utf-8')
    assert "'farmer_migration_intake__farmer_photo', 'farmer_intake__farmer_photo'" in retired


def test_import_configuration_has_a_fixed_id_and_points_at_the_form_own_data_model():
    text = sql('registry-configurations', 'g2p_registry_import_file_configurations.sql')
    assert re.search(rf"'{CONFIG}',\s*'{REGISTER}',\s*'{FORM}',\s*'{MODEL}',\s*'Farmer intake',", text)
    assert 'ON CONFLICT (import_file_configuration_id) DO UPDATE' in text
    assert 'https://oan.closedroominc.qzz.io/import-templates/' in text, 'the description links the template workbook'
    assert 'odk_to_farmer_intake' not in re.sub(r'^--.*$', '', text, flags=re.MULTILINE)
    assert f"('{FORM}','{REGISTER}'" in sql('register-metadata', 'g2p_intake_form_definitions.sql')


def test_data_model_key_paths_pattern_and_template_rows_are_upserts_on_the_import_envelope():
    # The statements of each file that hold this model's rows.
    seed = '\n'.join(statement for name in SEED for statement in (META / name).read_text(encoding='utf-8').split(';\n')
                     if f"('{MODEL}" in statement)
    assert f"('{MODEL}','FILE_IMPORT_TO_FARMER_INTAKE','$.headers.sender_id=>^Staff Portal$',NULL,TRUE)" in seed
    assert (f"('{MODEL}_key_path','{MODEL}','$.headers.message_id','$.headers.sender_id',"
            f"'$.headers.signature','$.body','FALSE','')") in seed
    assert re.search(rf"\('{MODEL}_pattern','{MODEL}','{REGISTER}','{FORM}',[^\n]*,'\$\.body',"
                     rf"'G2PPassThroughEnricherService'\)", seed)
    assert f"('{MODEL}_document','{TEMPLATE}','templates','{TEMPLATE}','seeder'" in seed
    assert f"('{MODEL}_template','{REGISTER}','{MODEL}','{MODEL}_document','FALSE'" in seed
    for key in ('"data_model_id"', '"key_path_id"', '"semantic_pattern_id"', '"document_id"', '"template_id"'):
        assert f'ON CONFLICT ({key}) DO UPDATE' in seed
    assert 'livestock' not in seed.lower()
    assert not re.search(r"odk_to_farmer_intake'?[,)]", re.sub(r'^--.*$', '', seed, flags=re.MULTILINE))


def test_pass_through_enricher_returns_the_row_unchanged_and_is_exported_by_name():
    # Loaded by path: the enricher package itself also imports the farmer models under their alias, which a plain
    # test run does not install. Core resolves the class by name on the package, so the export is checked as text.
    pytest.importorskip('openg2p_registry_core')
    import importlib.util

    package = ROOT / 'ingestion_pipeline' / 'enricher_services'
    spec = importlib.util.spec_from_file_location('farmer_pass_through', package / 'pass_through.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    payload = {'first_name': 'Sample'}
    assert module.G2PPassThroughEnricherService().enrich(payload, None) is payload
    assert 'from .pass_through import G2PPassThroughEnricherService' in (package / '__init__.py').read_text(encoding='utf-8')


def test_example_file_has_headers_only_and_every_column_is_documented():
    raw = (REPO / 'import-templates' / 'farmer_intake_import_template.csv').read_bytes()
    assert b'\r' not in raw and len(raw.decode('utf-8').splitlines()) == 1
    columns = header()
    assert len(columns) == len(set(columns))
    section = (REPO / 'docs/file-import.md').read_text(encoding='utf-8').split('## Farmer intake')[1].split('\n## ')[0]
    documented = dict(re.findall(r'^\| `(\w+)` \|[^|]*\|\s*(Yes|No|Conditional) \|', section, re.MULTILINE))
    assert list(documented) == columns
    assert {c for c, required in documented.items() if required == 'Yes'} == REQUIRED
    assert {c for c, required in documented.items() if required == 'Conditional'} == CONDITIONAL


def test_every_column_is_read_and_the_sections_are_the_odk_intake_sections():
    full = {column: '' for column in header()}
    full.update(BASE, has_national_id='yes', fayda_id='1234 5678 9012', middle_name='Middle', birth_date='1980-01-02 00:00:00',
                primary_phone_number='+251911000000', secondary_phone_number='0922000000', region='et04', zone='ET0404',
                latitude='9', longitude='38.7', land_id='PLOT-1', land_size='1.5', land_ownership_type='owner',
                education_level='primary', disabled='no', is_primary_cooperative_member='no',
                identity_document_type='fayda', marital_status='married', farming_type='crop farming')
    result = render(full)
    assert set(result) == set(SECTIONS)
    # A 12-digit FIN is the farmer's fin: the Fayda ID takes the 16-digit FAN only.
    assert result['farmer_identity'] == [{'import_source': 'FILE_IMPORT', 'has_national_id': True,
                                          'fin': '123456789012'}]
    full['fayda_id'] = '1234 5678 9012 3456'
    assert render(full)['farmer_identity'] == [{'import_source': 'FILE_IMPORT', 'has_national_id': True,
                                                'foundational_id': '1234567890123456'}]
    personal = result['farmer_personal_details'][0]
    assert (personal['gender'], personal['birth_date'], personal['marital_status']) == ('Male', '1980-01-02', 'married')
    assert personal['has_personal_phone'] is True
    assert [p['phone_number'] for p in result['farmer_phones']] == ['911000000', '0922000000']
    assert [p['is_primary'] for p in result['farmer_phones']] == [True, False]
    location = result['farmer_location'][0]
    assert location['geo_lowest_level_value_id'] == 'ET0404'
    assert [h['level_value_id'] for h in location['geo_code_hierarchy_json']['hierarchy']] == ['ET04', 'ET0404']
    land = result['farmer_lands'][0]
    assert re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-a[0-9a-f]{3}-[0-9a-f]{12}', land['internal_record_id'])
    assert (land['land_size'], land['unit'], land['land_ownership_type'], land['farming_type']) == (1.5, 'HECTARE', 'owner', 'crop_farming')
    for section in ('farmer_crops_intake', 'farmer_livestock_intake'):
        assert result[section] == []


def test_new_example_maps_all_submit_answers_and_legacy_headers_keep_the_old_shape():
    example = builder().EXAMPLE_ROW
    mapped = render(example)
    personal = mapped['farmer_personal_details'][0]
    assert {key: personal[key] for key in ('first_name_amharic', 'father_name_amharic',
                                           'grandfather_name_amharic', 'mother_tongue',
                                           'knows_exact_birth_date', 'farming_type', 'marital_status')} == {
        'first_name_amharic': 'አብነት', 'father_name_amharic': 'ምሳሌ',
        'grandfather_name_amharic': 'አርሶ', 'mother_tongue': 'Other',
        'knows_exact_birth_date': True, 'farming_type': 'crop_farming', 'marital_status': 'single'}
    assert mapped['farmer_consent'] == [{'consent_form': True}]
    assert mapped['household_information'][0]['other_farmer_in_household'] is False
    assert (mapped['farmer_lands'][0]['land_id'], mapped['farmer_lands'][0]['land_size'],
            mapped['farmer_lands'][0]['land_ownership_type'], mapped['farmer_lands'][0]['land_kebele'],
            mapped['farmer_lands'][0]['other_land_kebele']) == (
                'EXAMPLE-PLOT', 0.5, 'owner', '20102101001', 'Example other kebele')
    assert mapped['farmer_lands'][0]['geo_code_hierarchy_json']['hierarchy'] == [
        {'level_mnemonic': level, 'level_value_id': value, 'level_value_mnemonic': value}
        for level, value in (('REGION', 'ET02'), ('ZONE', 'ET0201'), ('WOREDA', 'ET020102'),
                             ('KEBELE', '20102101001'))]

    legacy_columns = set(header()) - {'has_national_id', 'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic',
                                      'mother_tongue', 'other_language', 'knows_exact_birth_date',
                                      'other_farmer_in_household', 'consent_form', 'land_kebele', 'other_land_kebele'}
    legacy = render({key: value for key, value in example.items() if key in legacy_columns})
    assert set(legacy) == set(SECTIONS) - {'farmer_consent'}
    assert 'farmer_consent' not in legacy
    assert legacy['farmer_personal_details'] == [{'gender': 'Female', 'first_name': 'Example',
                                                   'middle_name': 'Sample', 'last_name': 'Farmer',
                                                   'language_spoken': 'Amharic', 'local_language': 'Amharic',
                                                   'birth_date': '1980-01-02', 'farming_type': 'crop_farming',
                                                   'marital_status': 'single', 'has_personal_phone': False}]


def test_empty_consent_stays_missing_and_exact_birth_date_uses_birth_date_only_when_blank():
    for answer in ('', 'no', 'No', 'false', '0'):
        assert render({**BASE, 'consent_form': answer})['farmer_consent'] == [{}], answer

    inferred = render({**BASE, 'birth_date': '1980-01-02', 'knows_exact_birth_date': ''})
    assert inferred['farmer_personal_details'][0]['knows_exact_birth_date'] is True
    answered = render({**BASE, 'birth_date': '1980-01-02', 'knows_exact_birth_date': 'no'})
    assert answered['farmer_personal_details'][0]['knows_exact_birth_date'] is False
    assert answered['farmer_personal_details'][0]['birth_date'] == '1980-01-02'


def test_national_id_blank_falls_back_and_conflicting_explicit_answers_fail():
    assert render({**BASE, 'fayda_id': '123456789012'})['farmer_identity'][0]['has_national_id'] is True
    assert render({**BASE, 'has_national_id': '', 'fayda_id': '123456789012'})['farmer_identity'][0]['has_national_id'] is True
    assert render({**BASE, 'has_national_id': '', 'fayda_id': ''})['farmer_identity'][0]['has_national_id'] is False
    with pytest.raises(UndefinedError, match='Has national ID and Fayda ID do not match'):
        render({**BASE, 'has_national_id': 'yes', 'fayda_id': ''})
    with pytest.raises(UndefinedError, match='Has national ID and Fayda ID do not match'):
        render({**BASE, 'has_national_id': 'no', 'fayda_id': '123456789012'})


def test_land_location_is_stored_and_other_kebele_is_mutually_required():
    old = render({**BASE, 'land_id': 'SYNTHETIC-PLOT'})['farmer_lands'][0]
    assert not ({'land_kebele', 'other_land_kebele', 'geo_code_hierarchy_json'} & set(old))
    located = render({**BASE, 'land_id': 'SYNTHETIC-PLOT', 'region': 'et02', 'zone': 'ET0201',
                      'woreda': 'ET020102', 'land_kebele': '20102101001'})['farmer_lands'][0]
    assert located['land_kebele'] == '20102101001'
    assert located['geo_lowest_level_value_id'] == '20102101001'
    assert [unit['level_value_id'] for unit in located['geo_code_hierarchy_json']['hierarchy']] == [
        'ET02', 'ET0201', 'ET020102', '20102101001']
    lower_et = render({**BASE, 'land_id': 'SYNTHETIC-PLOT', 'region': 'et02', 'zone': 'et0201',
                       'woreda': 'et020102', 'land_kebele': 'et0201020101'})['farmer_lands'][0]
    assert [unit['level_value_id'] for unit in lower_et['geo_code_hierarchy_json']['hierarchy']] == [
        'ET02', 'ET0201', 'ET020102', 'ET0201020101']
    with pytest.raises(UndefinedError, match='Woreda is required when Land kebele is given'):
        render({**BASE, 'land_id': 'SYNTHETIC-PLOT', 'region': 'ET02', 'zone': 'ET0201',
                'land_kebele': '20102101001'})
    other = render({**BASE, 'land_id': 'SYNTHETIC-PLOT', 'other_land_kebele': 'Sample place'})['farmer_lands'][0]
    assert other['other_land_kebele'] == 'Sample place' and 'land_kebele' not in other
    assert 'geo_code_hierarchy_json' not in other


def test_crop_places_reads_the_land_hierarchy_levels():
    land = render({**BASE, 'land_id': 'SYNTHETIC-PLOT', 'region': 'ET02', 'zone': 'ET0201',
                   'woreda': 'ET020102', 'land_kebele': '20102101001'})['farmer_lands'][0]
    units = land['geo_code_hierarchy_json']['hierarchy']
    places = {str(unit.get('level_mnemonic')).lower(): unit.get('level_value_id') for unit in units}
    assert {key: places.get(key) for key in ('region', 'zone', 'woreda', 'kebele')} == {
        'region': 'ET02', 'zone': 'ET0201', 'woreda': 'ET020102', 'kebele': '20102101001'}


def test_new_template_example_passes_real_required_field_evaluator_and_old_row_fails_it():
    import importlib
    import sys
    import types

    services = ROOT / 'register_domain' / 'services'
    package = types.ModuleType('file_import_required_test_services')
    package.__path__ = [str(services)]
    sys.modules.setdefault(package.__name__, package)
    fi = importlib.import_module(f'{package.__name__}.form_integrity')
    example = builder().EXAMPLE_ROW
    mapped = render(example)
    farmer_id = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd'
    household_id = '9055ab43-c85d-4833-bd00-ca657bb72644'

    def widget(field, required=True, options=None, label=None):
        result = {'widget': 'text', 'widget-id': field, 'widget-label': label or field,
                  'widget-required': required, 'widget-data-path': f'{farmer_id}.{field}'}
        if options:
            result['widget-data-options'] = options
        return result

    def section(section_id, register, widgets):
        return {'section_id': section_id, 'title': section_id, 'register_id': register, 'is_list': False,
                'schema': {'panels': [{'widgets': widgets}]}}

    conditional = lambda field, value: {'actions': [{'action': 'require', 'condition': {
        'field': f'{farmer_id}.{field}', 'operator': 'equals', 'value': value}}]}
    personal_fields = ['first_name', 'last_name', 'gender', 'farming_type', 'marital_status',
                       'education_level', 'income_sources', 'mother_tongue', 'knows_exact_birth_date', 'is_psnp_user']
    personal_widgets = [widget(field) for field in personal_fields]
    personal_widgets += [widget(field, False, conditional('local_language', 'Amharic'), field) for field in
                         ('first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic')]
    personal_widgets += [
        widget('birth_date', False, conditional('knows_exact_birth_date', True)),
        widget('estimated_age', False, conditional('knows_exact_birth_date', False)),
        widget('other_language', False, conditional('mother_tongue', 'Other')),
    ]
    sections = [section('identity', farmer_id, [widget('has_national_id')]),
                section('personal', farmer_id, personal_widgets),
                section('consent', farmer_id, [widget('consent_form', label='consent_form')]),
                section('socio', farmer_id, [widget('income_sources'), widget('education_level')]),
                section('lookup', farmer_id, [widget('is_household_head')]),
                section('household', household_id, [
                    {'widget': 'number', 'widget-id': field, 'widget-label': field, 'widget-required': True,
                     'widget-data-path': f'{household_id}.{field}'}
                    for field in ('size_of_group', 'number_of_male_members', 'number_of_female_members',
                                  'other_land_owner', 'other_farmer_in_household')])]

    def rows_for(result):
        rows = {farmer_id: [{**result['farmer_identity'][0], **result['farmer_personal_details'][0], **result['farmer_consent'][0],
                             **result['farmer_household_lookup'][0],
                             **result['farmer_socio_economic_health'][0]}],
                household_id: result['household_information']}
        return rows

    metadata = (ROOT / 'meta_data' / 'register-metadata' / 'g2p_register_sections.sql').read_text(encoding='utf-8')
    assert all(f'"{field}"' in metadata for field in (
        'mother_tongue', 'knows_exact_birth_date', 'consent_form', 'other_farmer_in_household',
        'has_national_id', 'is_psnp_user',
        'other_land_owner', 'size_of_group', 'number_of_male_members', 'number_of_female_members',
        'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic'))
    for field in ('first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic'):
        assert metadata.count(f'"widget-label": "{field}"') == 3
    translations = sql('registry-configurations', 'registry_languages.sql')
    language_rows = re.findall(r"^\('([^']+)','([^']+)','([^']+)'", translations, re.MULTILINE)
    assert len(language_rows) == 1 and language_rows[0][1] == 'en'
    for key, label in (('first_name_amharic', 'First name in Amharic'),
                       ('father_name_amharic', "Father''s name in Amharic"),
                       ('grandfather_name_amharic', "Grandfather''s name in Amharic")):
        assert f'"{key}": "{label}"' in translations
    assert fi.required_problems(sections, rows_for(mapped), {}) == []
    for answer in ('', 'no'):
        missing_consent = render({**example, 'consent_form': answer})
        assert fi.required_problems(sections, rows_for(missing_consent), {}), answer
    date_fallback = render({**example, 'knows_exact_birth_date': ''})
    assert date_fallback['farmer_personal_details'][0]['knows_exact_birth_date'] is True
    assert fi.required_problems(sections, rows_for(date_fallback), {}) == []
    approximate = render({**example, 'knows_exact_birth_date': 'no'})
    assert approximate['farmer_personal_details'][0]['birth_date'] == '1980-01-02'
    assert approximate['farmer_personal_details'][0]['knows_exact_birth_date'] is False
    assert fi.required_problems(sections, rows_for(approximate), {})

    old_example = {key: value for key, value in example.items() if key in
                   (set(header()) - {'has_national_id', 'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic',
                                     'mother_tongue', 'other_language', 'knows_exact_birth_date',
                                     'other_farmer_in_household', 'consent_form', 'land_kebele', 'other_land_kebele'})}
    old_mapped = render(old_example)
    old_rows = {farmer_id: [old_mapped['farmer_personal_details'][0], {}], household_id: old_mapped['household_information']}
    assert fi.required_problems(sections, old_rows, {})


def test_gen1_location_codes_are_kept_as_given():
    # openg2p-data #97: Gen1 codes do not nest and some kebele ids are lower case.
    location = render({**BASE, 'region': ' et03 ', 'zone': 'ET0311', 'woreda': '31512',
                       'kebele': '03113151299_pula_new'})['farmer_location'][0]
    assert location['geo_lowest_level_value_id'] == '03113151299_pula_new'
    assert [h['level_value_id'] for h in location['geo_code_hierarchy_json']['hierarchy']] == [
        'ET03', 'ET0311', '31512', '03113151299_pula_new']


def test_a_head_starts_a_household_with_the_farmer_as_its_only_member():
    result = render({**BASE, 'gender': 'f', 'middle_name': 'Middle'})
    assert result['farmer_household_lookup'] == [{'is_household_head': True}]
    assert result['household_information'] == [{'household_head': 'Sample Middle Farmer', 'size_of_group': 1,
                                                 'number_of_male_members': 0, 'number_of_female_members': 1,
                                                 'other_land_owner': False}]
    assert result['hh_members'] == [{'first_name': 'Sample', 'last_name': 'Farmer', 'gender': 'Female',
                                     'is_head': True, 'relationship_to_the_head': 'Head', 'middle_name': 'Middle'}]
    other = render({**BASE, 'is_household_head': 'No'})
    assert other['farmer_household_lookup'] == [{'is_household_head': False}]
    assert other['household_information'] == [] and other['hh_members'] == []


def test_the_farmer_id_is_never_imported_and_no_land_without_land_columns():
    result = render({**BASE, 'farmer_id': 'FR-000000000001'})
    assert 'FR-000000000001' not in json.dumps(result)
    assert result['farmer_lands'] == [] and result['farmer_identity'][0]['has_national_id'] is False


# The platform worker renders in ChainableUndefined (a missing key never raises) from 1.2 on, in plain Undefined before.
@pytest.mark.parametrize('undefined', [Undefined, ChainableUndefined])
@pytest.mark.parametrize('change,message', [
    ({'first_name': ''}, 'First name is required'),
    ({'last_name': ''}, 'Last name is required'),
    ({'gender': ''}, 'Gender is required'),
    ({'is_household_head': ''}, 'Is household head is required (yes or no)'),
    ({'is_household_head': 'maybe'}, 'Is household head must be yes or no, not "maybe"'),
    ({'fayda_id': '12345'}, 'Fayda ID must be a 16-digit FAN or a 12-digit FIN'),
    ({'birth_date': '02/01/1980'}, 'Birth date must be a date as YYYY-MM-DD, for example 1980-01-02'),
    ({'land_size': 'big'}, 'Land size must be a number, not "big"'),
    ({'household_size': '2.5'}, 'Household size must be a whole number, not "2.5"'),
    ({'latitude': '91', 'longitude': '38'}, 'Latitude must be between -90 and 90'),
    ({'latitude': '9', 'longitude': '181'}, 'Longitude must be between -180 and 180'),
    ({'latitude': '9'}, 'Latitude and longitude must be given together'),
    ({'zone': 'ET0404'}, 'Zone needs the region as well'),
    ({'kebele': 'ET04040404'}, 'Kebele needs the woreda as well'),
    ({'gender': 'X'}, 'Gender: choose a code from the list, not "X"'),
    ({'marital_status': 'engaged'}, 'Marital status: choose a code from the list, not "engaged"'),
    ({'land_ownership_type': 'owned'}, 'Land ownership type: choose a code from the list, not "owned"'),
    ({'land_unit': 'feet'}, 'Land unit: choose a code from the list, not "feet"'),
    ({'primary_commodity': 'tef'}, 'Primary commodity: choose a code from the list, not "tef"'),
])
def test_a_value_the_template_cannot_read_fails_the_row_with_a_plain_sentence(change, message, undefined):
    with pytest.raises(UndefinedError) as refused:
        render({**BASE, **change}, undefined)
    assert str(refused.value) == message


# The import template workbook and the code lists: one source (scripts/import_templates/build_import_template.py).
BUILD = REPO / 'scripts' / 'import_templates' / 'build_import_template.py'
SNAPSHOT = REPO / 'import-templates' / 'farmer_intake_code_lists.json'


def builder():
    import importlib.util

    spec = importlib.util.spec_from_file_location('farmer_import_template_builder', BUILD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_code_lists_are_from_the_openg2p_data_commit_the_seed_pins():
    snapshot = json.loads(SNAPSHOT.read_text(encoding='utf-8'))
    dockerfile = (REPO / 'docker' / 'db-seed' / 'Dockerfile').read_text(encoding='utf-8')
    assert f"ARG OPENG2P_DATA_REF={snapshot['openg2p_data_ref']}" in dockerfile, 'rebuild: build_import_template.py --pack'
    module = builder()
    used = {spec[3] for spec in module.COLUMNS.values() if spec[2] == 'code'}
    assert set(snapshot['lists']) == used and all(snapshot['lists'][a] for a in used)


def test_every_coded_column_reads_that_list_in_the_section_metadata():
    seeds = ''.join(path.read_text(encoding='utf-8') for path in META.rglob('*.sql'))
    for column, spec in builder().COLUMNS.items():
        if spec[2] == 'code':
            assert re.search(rf"[\"']{spec[3]}[\"']", seeds), (column, spec[3])


def test_the_jinja_code_list_block_is_what_the_builder_generates():
    module = builder()
    lists = json.loads(SNAPSHOT.read_text(encoding='utf-8'))['lists']
    text = (ROOT / 'templates' / TEMPLATE).read_text(encoding='utf-8')
    assert module.BLOCK.search(text).group(2) == module.jinja_block(lists), 'rebuild: build_import_template.py --from-snapshot'


def test_builder_columns_are_the_csv_header_and_the_documented_required_columns():
    columns = builder().COLUMNS
    assert list(columns) == header()
    assert {c for c, spec in columns.items() if spec[1]} == REQUIRED | CONDITIONAL


def test_workbook_has_the_header_dropdowns_and_the_code_lists():
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.load_workbook(REPO / 'import-templates' / 'farmer_intake_import_template.xlsx')
    assert book.sheetnames == ['Farmer intake', 'Code lists', 'Columns']
    sheet = book['Farmer intake']
    assert [c.value for c in sheet[1]] == header()
    assert all(sheet.cell(row=2, column=index).value is None for index in range(1, sheet.max_column + 1))
    lists = json.loads(SNAPSHOT.read_text(encoding='utf-8'))['lists']
    codes = book['Code lists']
    for index in range(1, codes.max_column + 1, 2):
        attribute = codes.cell(row=1, column=index).value
        values = [codes.cell(row=r, column=index).value for r in range(2, codes.max_row + 1)]
        assert [v for v in values if v] == [code for code, _ in lists[attribute]], attribute
    formulas = {str(rule.sqref).split(':')[0]: rule.formula1 for rule in sheet.data_validations.dataValidation}
    gender = header().index('gender') + 1
    assert formulas[f'{openpyxl.utils.get_column_letter(gender)}2'].startswith("'Code lists'!")
    assert formulas[f"{openpyxl.utils.get_column_letter(header().index('disabled') + 1)}2"] == '"yes,no"'
    about = [row[0].value for row in book['Columns'].iter_rows(min_row=2) if row[0].value in columns_set()]
    assert about == header()
    details = book['Columns']
    assert [cell.value for cell in details[1]] == ['column', 'name', 'example', 'required', 'when', 'maps to', 'format', 'code list']
    module = builder()
    assert {details.cell(row=row, column=1).value: details.cell(row=row, column=2).value
            for row in range(2, len(header()) + 2)} == {
                c: module.DISPLAY_NAMES.get(c, c.replace('_', ' ').capitalize()) for c in header()}
    assert {details.cell(row=row, column=1).value: details.cell(row=row, column=3).value
            for row in range(2, len(header()) + 2)} == {c: module.EXAMPLE_ROW.get(c) or None for c in header()}
    requirement_rows = {details.cell(row=row, column=1).value: details.cell(row=row, column=4).value
                        for row in range(2, len(header()) + 2)}
    assert requirement_rows['land_kebele'] == 'when a land is given and other_land_kebele is empty'
    assert requirement_rows['other_land_kebele'] == 'when a land is given and land_kebele is empty'
    assert requirement_rows['disabled'] == 'no'
    fills = {sheet.cell(row=1, column=index).value: sheet.cell(row=1, column=index).fill.fgColor.rgb
             for index in range(1, sheet.max_column + 1)}
    assert fills['has_national_id'] != fills['land_kebele'] and fills['land_kebele'] != fills['first_name']


def columns_set():
    return set(header())


def test_the_code_lists_in_the_documentation_are_the_snapshot():
    lists = json.loads(SNAPSHOT.read_text(encoding='utf-8'))['lists']
    section = (REPO / 'docs/file-import.md').read_text(encoding='utf-8').split('\n## Code lists')[1].split('\n## ')[0]
    rows = dict(re.findall(r'^\| `(\w+)` \|[^|]*\| (.*) \|$', section, re.MULTILINE))
    assert set(rows) == set(lists)
    for attribute, values in lists.items():
        if len(values) >= 20:
            assert rows[attribute].startswith(f'{len(values)} '), attribute
        else:
            assert re.findall(r'`([^`]+)`', rows[attribute]) == [code for code, _ in values], attribute


def test_a_code_is_the_new_code_the_registry_stores_and_an_exact_code_wins():
    # An old code (BASIC, before the pack took the Gen1 code basic) is read as the new code.
    result = render({**BASE, 'education_level': 'BASIC', 'land_ownership_type': 'crop_share', 'land_id': 'PLOT-1'})
    assert result['farmer_socio_economic_health'][0]['education_level'] == 'basic'
    assert result['farmer_lands'][0]['land_ownership_type'] == 'crop_share'
    # CROP_SHARE took the Gen1 code crop_share.
    assert render({**BASE, 'land_ownership_type': 'CROP_SHARE', 'land_id': 'PLOT-1'})['farmer_lands'][0]['land_ownership_type'] == 'crop_share'


def test_a_minimal_row_sends_one_record_in_every_single_record_section():
    # The platform refuses an intake whose subject section holds no record ("Subject register section
    # 'farmer_documents' must contain exactly one record"), so these sections always carry one, as the
    # ODK intake sends them; an empty answer is an empty record.
    result = render({**BASE, 'is_household_head': 'no'})
    for section in ('farmer_household_lookup', 'farmer_identity', 'farmer_personal_details',
                    'farmer_socio_economic_health', 'farmer_location', 'farmer_membership'):
        assert len(result[section]) == 1, section
