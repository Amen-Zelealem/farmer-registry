"""The data migration form asks Yes/No questions as optional dropdowns; Farmer registration is left as it is."""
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


def test_the_data_consent_stays_a_required_radio():
    schema = section(yes_no('consent_form'))
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, schema))['consent_form']
    assert w['widget'] == 'radio' and w['widget-required'] is True


def test_a_required_question_that_is_not_yes_no_stays_required():
    text = {'widget': 'text', 'widget-id': 'size_of_group', 'widget-required': True}
    w = widgets(m.for_form(m.MIGRATION_FORM_ID, section(text)))['size_of_group']
    assert w['widget-required'] is True


def test_farmer_registration_and_the_stored_schema_are_left_unchanged():
    schema = section(yes_no('other_land_owner'))
    assert m.for_form(REGISTRATION_FORM_ID, schema) is schema
    m.for_form(m.MIGRATION_FORM_ID, schema)
    assert widgets(schema)['other_land_owner']['widget'] == 'radio'
