"""The dedup service's Fayda result for an approved farmer: what it may hold and where each value goes."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'nidp_message', ROOT / 'src/openg2p_registry_farmer_extension/external_integrations/nidp/message.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)

REG = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd'
FIN, FAN = '123456789012', '1234567890123456'


def widget(field, readonly=False, kind='input'):
    return {'widget-id': field, 'widget-type': kind, 'widget-readonly': readonly,
            'widget-data-path': f'{REG}.{field}'}


def schema(*widgets, editable=True):
    return {'section-editable': editable, 'panels': [{'panel-id': 'p', 'panels': [{'widgets': list(widgets)}]}]}


SECTIONS = [
    ('farmer_data_migration', 'farmer_farmer_tab', schema(widget('fayda_validated', True), editable=False)),
    ('farmer_header', 'farmer_farmer_tab', schema(widget('record_image_document_id'))),
    ('farmer_identity', 'farmer_farmer_tab', schema(widget('foundational_id'), widget('has_national_id'),
                                                    widget('fin'))),
    ('farmer_personal_details', 'farmer_farmer_tab', schema(
        widget('first_name'), widget('middle_name'), widget('last_name'), widget('gender'),
        widget('birth_date'), widget('birth_date_ec'), widget('estimated_age', True))),
    ('farmer_farmer_personal_identification_section_01', None, schema(widget('first_name'))),
]


def payload(**overrides):
    base = {'internal_record_id': 'F1', 'checked_id': FIN, 'checked_id_column': 'fin', 'verdict': 'verified',
            'values': {'first_name': 'Abebe', 'gender': 'Male', 'birth_date': '1990-01-02',
                       'foundational_id': FAN, 'fin': FIN, 'has_national_id': True,
                       'fayda_validated': True, 'fayda_response': 'PROCESSED', 'fin_status': 'valid',
                       'foundational_id_expiry_date': '2027-12-12', 'enrichment_status': 'COMPLETED'},
            'photo': {'name': 'fayda_photo.jpg', 'type': 'image/jpeg', 'data': 'aGk='}}
    return {**base, **overrides}


def test_verified_result_splits_profile_and_status():
    result = m.parse_result(payload())
    assert (result.internal_record_id, result.checked_id, result.checked_id_column) == ('F1', FIN, 'fin')
    assert set(result.profile) == {'first_name', 'gender', 'birth_date', 'foundational_id', 'fin', 'has_national_id'}
    assert set(result.status) == {'fayda_validated', 'fayda_response', 'fin_status', 'fin_validated', 'fin_response',
                                  'foundational_id_expiry_date', 'enrichment_status'}
    assert result.photo['data'] == 'aGk='


def test_a_rid_result_is_the_rids_own_result_too():
    result = m.parse_result(payload(checked_id='1' * 29, checked_id_column='rid', verdict='invalid', photo=None,
                                    values={'fayda_validated': False, 'fayda_response': 'REJECTED'}))
    assert (result.status['rid_validated'], result.status['rid_response']) == (False, 'REJECTED')
    assert 'rid_validated' not in m.parse_result(payload()).status


def test_status_only_result():
    result = m.parse_result(payload(verdict='invalid', photo=None, values={
        'fayda_validated': False, 'fayda_response': 'REJECTED', 'fin_status': 'invalid', 'fin_description': 'nope'}))
    assert (result.profile, result.photo) == ({}, None)


@pytest.mark.parametrize('change, problem', [
    ({'values': {'first_name': 'A', 'surprise': 1}}, 'not allowed'),
    ({'verdict': 'invalid', 'photo': None}, 'only with a verified result'),
    ({'verdict': 'invalid', 'values': {'fayda_validated': False}}, 'photo must be'),
    ({'values': {'gender': 'M'}}, 'Male or Female'),
    ({'values': {'birth_date': '02/01/1990'}}, 'YYYY-MM-DD'),
    ({'values': {'foundational_id': '123'}}, '16 digits'),
    ({'values': {'fayda_validated': 'yes'}}, 'true or false'),
    ({'checked_id_column': 'phone'}, 'checked_id_column'),
    ({'verdict': 'great'}, 'unknown verdict'),
    ({'internal_record_id': ''}, 'internal_record_id'),
    ({'values': {}}, 'non-empty'),
    ({'photo': {'data': 'x' * (m.MAX_PHOTO_BYTES + 1)}}, 'larger than'),
])
def test_refusals(change, problem):
    with pytest.raises(m.InvalidNidpMessage, match=problem):
        m.parse_result(payload(**change))


def test_payload_of():
    assert m.payload_of({'body': {'message': {'payload': {'a': 1}}}}) == {'a': 1}
    with pytest.raises(m.InvalidNidpMessage):
        m.payload_of({'body': {'message': {}}})


def test_editable_fields_skip_read_only_tables_and_locked_sections():
    assert m.editable_fields(SECTIONS[3][2], REG) == {'first_name', 'middle_name', 'last_name', 'gender',
                                                      'birth_date', 'birth_date_ec'}
    assert m.editable_fields(SECTIONS[0][2], REG) == set()
    assert m.editable_fields(schema(widget('lands', kind='table')), REG) == set()


def test_route_groups_changed_values_by_section():
    current = {'first_name': 'Abe', 'gender': 'Male', 'birth_date': '1980-01-01', 'birth_date_ec': '1972-04-22',
               'estimated_age': 46, 'fin': FIN}
    values = {'first_name': 'Abebe', 'gender': 'Male', 'birth_date': '1990-01-02', 'foundational_id': FAN,
              'fin': FIN, 'has_national_id': True, 'record_image_document_id': 'doc-1',
              'first_name_amharic': 'አበበ'}
    changes, unplaced = m.route(values, SECTIONS, REG, current)
    by = {c.section_id: (c.tab_id, c.values) for c in changes}
    assert by == {
        'farmer_header': ('farmer_farmer_tab', {'record_image_document_id': 'doc-1'}),
        'farmer_identity': ('farmer_farmer_tab', {'foundational_id': FAN, 'has_national_id': True}),
        # gender and fin are unchanged; birth_date_ec goes with the new birth date, estimated_age is read-only
        'farmer_personal_details': ('farmer_farmer_tab', {'first_name': 'Abebe', 'birth_date': '1990-01-02',
                                                          'birth_date_ec': None}),
    }
    assert unplaced == ['first_name_amharic']


def test_nothing_changed_means_no_change_request():
    assert m.route({'first_name': 'Abe'}, SECTIONS, REG, {'first_name': 'Abe'}) == ([], [])
