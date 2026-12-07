"""The connector's sections before they reach the intake form."""
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1]/'src/openg2p_registry_farmer_extension/pula/sections.py'
SPEC = importlib.util.spec_from_file_location('pula_sections', PATH)
sections = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sections)
TRANSFORM = Path(__file__).resolve().parents[1]/'src/openg2p_registry_farmer_extension/odk/transform.py'


def message(**overrides):
    value = {'pula_id': 'ET-1', 'sections': {
        'farmer_household_lookup': [{'is_household_head': True}],
        'farmer_lands': [{'land_ref': 'land-1', 'land_id': 'A'}, {'land_ref': 'land-2', 'land_id': 'B'}],
        'farmer_crops_intake': [{'link_land_ref': 'land-2', 'commodity': 'CROP_MAIZE'}],
        'farmer_farm_inputs_intake': [{'link_land_ref': 'land-1'}],
        'farmer_livestock_intake': [],
    }}
    value.update(overrides)
    return value


def no_household(head):
    raise AssertionError('not expected')


class PulaSectionsTests(unittest.TestCase):
    def test_allowed_sections_are_the_intake_forms(self):
        text = TRANSFORM.read_text(encoding='utf-8')
        for name in sections.ALLOWED_SECTIONS - {'farmer_email'}:
            self.assertIn(f'"{name}"', text)

    def test_children_link_to_their_own_lands_new_uuid(self):
        out = sections.prepare(message(), no_household)
        lands = out['farmer_lands']
        self.assertNotEqual(lands[0]['internal_record_id'], lands[1]['internal_record_id'])
        self.assertEqual(out['farmer_crops_intake'][0]['link_internal_record_id'], lands[1]['internal_record_id'])
        self.assertEqual(out['farmer_farm_inputs_intake'][0]['link_internal_record_id'],
                         lands[0]['internal_record_id'])
        self.assertNotIn('land_ref', lands[0])
        self.assertNotIn('link_land_ref', out['farmer_crops_intake'][0])

    def test_a_partner_cannot_choose_record_ids_or_a_household(self):
        value = message()
        value['sections']['farmer_household_lookup'][0]['link_internal_record_id'] = 'someone-elses'
        value['sections']['farmer_lands'][0]['internal_record_id'] = 'chosen'
        out = sections.prepare(value, no_household)
        self.assertNotIn('link_internal_record_id', out['farmer_household_lookup'][0])
        self.assertNotEqual(out['farmer_lands'][0]['internal_record_id'], 'chosen')

    def test_unknown_section_is_refused(self):
        value = message()
        value['sections']['g2p_anything'] = [{}]
        with self.assertRaisesRegex(ValueError, 'unknown sections'):
            sections.prepare(value, no_household)

    def test_child_of_a_foreign_land_is_refused(self):
        value = message()
        value['sections']['farmer_crops_intake'][0]['link_land_ref'] = 'land-9'
        with self.assertRaisesRegex(ValueError, 'names no land'):
            sections.prepare(value, no_household)

    def test_member_joins_the_heads_household(self):
        out = sections.prepare(message(head_pula_id='ET-HEAD'), lambda head: f'household-of-{head}')
        self.assertEqual(out['farmer_household_lookup'][0]['link_internal_record_id'], 'household-of-ET-HEAD')

    def test_member_cannot_also_enter_a_household(self):
        value = message(head_pula_id='ET-HEAD')
        value['sections']['hh_members'] = [{'is_head': True}]
        with self.assertRaisesRegex(ValueError, 'cannot enter a new one'):
            sections.prepare(value, lambda head: 'h')

    def test_missing_sections_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'sections are missing'):
            sections.prepare({'pula_id': 'ET-1'}, no_household)


if __name__ == '__main__':
    unittest.main()
