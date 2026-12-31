"""The data migration form asks nothing as required except the consent; Farmer registration is left as it is."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'migration_form', ROOT / 'src/openg2p_registry_farmer_extension/register_domain/services/migration_form.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)

REGISTRATION_FORM_ID = 'a1a4d25a-1cd4-4356-abac-8782382649'
YES_NO = {'type': 'static', 'options': [{'label': 'Yes', 'value': True}, {'label': 'No', 'value': False}]}


def yes_no(widget_id, widget='radio', **extra):
    return {'widget': widget, 'widget-id': widget_id, 'widget-required': True,
            'widget-data-source': YES_NO, **extra}


def section(*widgets):
    return {'section-title': 'S', 'panels': [{'panel-id': 'p', 'widgets': list(widgets)}]}


def widgets(schema):
    return {w['widget-id']: w for w in schema['panels'][0]['widgets']}


def test_a_required_yes_no_radio_becomes_an_optional_dropdown():
    schema = section(yes_no('other_land_owner', **{'widget-data-format': {'layout': 'horizontal'}}))
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, schema))['other_land_owner']
    assert w['widget'] == 'select'
    assert w['widget-required'] is False
    assert 'widget-data-format' not in w


def test_a_require_rule_on_a_yes_no_question_is_dropped_and_other_rules_kept():
    rules = {'actions': [{'action': 'require', 'condition': {}}, {'action': 'show', 'condition': {}}]}
    schema = section(yes_no('is_farmer', widget='select', **{'widget-data-options': rules}))
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, schema))['is_farmer']
    assert [a['action'] for a in w['widget-data-options']['actions']] == ['show']


def test_the_data_consent_stays_a_required_yes_only_select():
    schema = section(yes_no('consent_form', widget='select', **{'widget-data-source': {
        'type': 'static', 'options': [{'label': 'consent_agree', 'value': True}]}}))
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, schema))['consent_form']
    assert w['widget'] == 'select' and w['widget-required'] is True
    assert w['widget-data-source']['options'] == [{'label': 'consent_agree', 'value': True}]
    assert 'widget-data-options' not in w


def test_every_other_field_table_and_column_is_optional():
    text = {'widget': 'text', 'widget-id': 'size_of_group', 'widget-required': True,
            'widget-data-options': {'action': 'require', 'condition': {}}}
    table = {'widget': 'dialog-table', 'widget-id': 'phones_table', 'widget-required': True,
             'widget-data-columns': [{'widget': 'phone', 'column-key': 'phone_number', 'widget-required': True}]}
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, section(text, table)))
    assert w['size_of_group']['widget-required'] is False and 'widget-data-options' not in w['size_of_group']
    assert w['phones_table']['widget-required'] is False
    assert w['phones_table']['widget-data-columns'][0]['widget-required'] is False


def test_farmer_registration_and_the_stored_schema_are_left_unchanged():
    schema = section(yes_no('other_land_owner'))
    assert m.for_form(REGISTRATION_FORM_ID, schema) is schema
    m.for_form(m.MIGRATION_FORM_ID, schema)
    assert widgets(schema)['other_land_owner']['widget'] == 'radio'
