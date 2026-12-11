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

    def test_lands_get_new_ids_and_children_are_left_to_the_farmer(self):
        out = sections.prepare(message(), no_household)
        lands = out['farmer_lands']
        self.assertNotEqual(lands[0]['internal_record_id'], lands[1]['internal_record_id'])
        # A crop, farm input or livestock row belongs to the farmer, whom the
        # intake save links it to; a land's id would be refused (land_link_validation).
        self.assertNotIn('link_internal_record_id', out['farmer_crops_intake'][0])
        self.assertNotIn('link_internal_record_id', out['farmer_farm_inputs_intake'][0])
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

    def test_malformed_rows_are_refused_not_crashed(self):
        for section, rows in (('farmer_identity', 'x'), ('farmer_identity', ['x']), ('farmer_identity', [None]),
                              ('farmer_identity', [[1, 2]]), ('farmer_lands', {'land_ref': 'a'}),
                              ('farmer_household_lookup', [5])):
            value = message()
            value['sections'][section] = rows
            with self.subTest(section=section, rows=rows), self.assertRaises(ValueError):
                sections.prepare(value, no_household)

    def test_malformed_payloads_are_refused(self):
        for value in (None, [], 'x', {'sections': ['farmer_identity']}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sections.prepare(value, no_household)

    def test_unhashable_or_long_land_refs_are_refused(self):
        for ref in (['land-1'], {'a': 1}, 7, 'x' * 101):
            value = message()
            value['sections']['farmer_lands'][0]['land_ref'] = ref
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, 'own land_ref'):
                sections.prepare(value, no_household)
            value = message()
            value['sections']['farmer_crops_intake'][0]['link_land_ref'] = ref
            with self.subTest(link=ref), self.assertRaisesRegex(ValueError, 'names no land'):
                sections.prepare(value, no_household)

    def test_bad_head_pula_id_is_refused(self):
        for head in ([1], {'id': 1}, True, 'x' * 101):
            with self.subTest(head=head), self.assertRaisesRegex(ValueError, 'head_pula_id'):
                sections.prepare(message(head_pula_id=head), lambda head: 'h')

    def test_rows_per_section_are_bounded(self):
        value = message()
        value['sections']['farmer_phones'] = [{}] * (sections.MAX_ROWS + 1)
        with self.assertRaisesRegex(ValueError, 'at most'):
            sections.prepare(value, no_household)
        value = message()
        value['sections']['farmer_lands'] = [{'land_ref': f'l{n}'} for n in range(sections.MAX_LANDS + 1)]
        value['sections']['farmer_crops_intake'] = []
        value['sections']['farmer_farm_inputs_intake'] = []
        with self.assertRaisesRegex(ValueError, 'at most'):
            sections.prepare(value, no_household)
        value['sections']['farmer_lands'].pop()
        self.assertEqual(len(sections.prepare(value, no_household)['farmer_lands']), sections.MAX_LANDS)

    def test_missing_sections_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'sections are missing'):
            sections.prepare({'pula_id': 'ET-1'}, no_household)


if __name__ == '__main__':
    unittest.main()
