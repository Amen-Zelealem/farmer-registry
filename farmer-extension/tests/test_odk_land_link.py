"""Crop, livestock and farm-input rows belong to the farmer; their land is not recorded.

Their master register is Farmer, so the mapper sends no parent link for them
(the farmer on the same form becomes the parent on approval). The form's land
answers (crop_land_id, livestock_land_id, farm_input_land_id) are not recorded
for now, and a row is never refused because of them.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1]/'src/openg2p_registry_farmer_extension/odk/transform.py'
SPEC = importlib.util.spec_from_file_location('land_link_mapper', PATH)
mapper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mapper)

CHILD_SECTIONS = ('farmer_crops_intake', 'farmer_livestock_intake', 'farmer_farm_inputs_intake')


def submission():
    return {
        'land_info': {'land_info_repeat': [
            {'land_id': 'PARCEL-A', 'oan_land_id': 'native-land-a'},
            {'land_id': 'PARCEL-B', 'oan_land_id': 'native-land-b'},
        ]},
        'crop_information': {'crop_repeat': [{'crop_name': 'maize', 'crop_land_id': 'PARCEL-B'}]},
        'livestock_info': {'livestock_repeat': [{'animal': 'cattle', 'livestock_land_id': 'PARCEL-A', 'num_animals': 2}]},
        'farm_input_land_id': 'PARCEL-B',
        'access_to_finance': {'finance_access': 'yes', 'finance': 'loan insurance'},
    }


class LandLinkTests(unittest.TestCase):
    def assert_no_land_and_no_link(self, sections):
        for section in CHILD_SECTIONS:
            for row in sections[section]:
                self.assertNotIn('land_id', row)
                self.assertNotIn('link_internal_record_id', row)

    def test_rows_have_no_land_and_no_parent_link(self):
        value = submission()
        original = deepcopy(value)
        sections = mapper.intake_sections(value)
        self.assert_no_land_and_no_link(sections)
        self.assertEqual(sections['farmer_crops_intake'][0]['commodity'], 'CROP_MAIZE')
        self.assertEqual(sections['farmer_livestock_intake'][0]['head_count'], 2)
        self.assertEqual(sections['farmer_farm_inputs_intake'][0]['finance_access_types'], ['LOAN', 'INSURANCE'])
        self.assertEqual(value, original)

    def test_missing_land_answer_keeps_the_row(self):
        value = submission()
        del value['crop_information']['crop_repeat'][0]['crop_land_id']
        sections = mapper.intake_sections(value)
        self.assert_no_land_and_no_link(sections)
        self.assertEqual(sections['farmer_crops_intake'][0]['commodity'], 'CROP_MAIZE')

    def test_unknown_land_answer_keeps_the_row(self):
        value = submission()
        value['farm_input_land_id'] = 'REMOVED-PARCEL'
        value['crop_information']['crop_repeat'][0]['oan_land_id'] = 'native-land-a'
        sections = mapper.intake_sections(value)
        self.assert_no_land_and_no_link(sections)
        self.assertEqual(len(sections['farmer_farm_inputs_intake']), 1)

    def test_no_land_matcher_is_left(self):
        self.assertFalse(hasattr(mapper, 'child_land'))
