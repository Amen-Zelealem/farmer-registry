"""A connector's sections (Pula's today) before they reach the intake form."""
from pathlib import Path
import unittest

from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)

TRANSFORM = Path(__file__).resolve().parents[1]/'src/openg2p_registry_farmer_extension/odk/transform.py'


def message(**overrides):
    value = {'pula_id': 'ET-1', 'sections': {
        'farmer_household_lookup': [{'is_household_head': True}],
        'farmer_identity': [{'pula_id': 'ET-1', 'import_source': 'PULA'}],
        'farmer_lands': [{'land_ref': 'land-1', 'land_id': 'A'}, {'land_ref': 'land-2', 'land_id': 'B'}],
        'farmer_crops_intake': [{'link_land_ref': 'land-2', 'commodity': 'CROP_MAIZE'}],
        'farmer_farm_inputs_intake': [{'link_land_ref': 'land-1'}],
        'farmer_livestock_intake': [],
    }}
    value.update(overrides)
    return value


def no_household(household, source):
    raise AssertionError('not expected')


def new_farmer_session():
    """A session in which the registry knows no farmer by the message's Pula ID."""
    from unittest.mock import MagicMock

    session = MagicMock()
    session.execute.return_value.first.return_value = None
    return session


def prepare(raw, household_of):
    return sections.prepare_sections(raw, household_of)[0]


class PulaDciMessageTests(unittest.TestCase):
    def test_the_seeded_paths_read_a_dci_message(self):
        """The business payload, signature and enricher class the seed names, on a message as it is sent."""
        import re
        from types import SimpleNamespace

        from openg2p_registry_core.helpers import PatternMatcher
        from openg2p_registry_farmer_extension.ingestion_pipeline import enricher_services

        rules = TRANSFORM.parents[1]/'meta_data/registry-inbound-message-rules'
        sql = '\n'.join(line for name in ('incoming_model_key_paths.sql', 'incoming_model_semantic_patterns.sql')
                        for line in (rules/name).read_text(encoding='utf-8').splitlines() if 'pula_to_farmer_intake' in line)
        path, name = re.search(r"'(\$\.body\.message\.search_response[^']*)','(\w+)'\)", sql).groups()
        self.assertIn("'$.body.signature','$.body.message'", sql)
        envelope = {'body': {'signature': 's', 'header': {}, 'message': {'search_response': [
            {'data': {'reg_type': 'Farmer', 'reg_record_type': 'Farmer', 'reg_records': [message()]}}]}}}
        record = PatternMatcher().get_business_payload(
            SimpleNamespace(key_path_for_business_payload=path), envelope)
        self.assertEqual(record, message())
        out = getattr(enricher_services, name)().enrich(record, new_farmer_session())
        self.assertEqual(out['actor'], 'Pula Integration')
        self.assertEqual(len(out['oan_intake_sections']['farmer_lands']), 2)
        self.assertEqual(record, message(), 'the stored message is not changed')
        self.assertEqual(name, 'G2PDciFarmerCreateEnricherService', 'one enricher creates every farmer')

    def test_a_dci_person_record_goes_on_unchanged(self):
        from unittest.mock import MagicMock

        record = {'identifier': [{'identifier_type': 'FAN', 'identifier_value': '1000000000000001'}],
                  'name': {'given_name': 'Abebe'}}
        session = MagicMock()
        out = sections.G2PDciFarmerCreateEnricherService().enrich(record, session)
        self.assertIs(out, record)
        session.execute.assert_not_called()


class PulaSectionsTests(unittest.TestCase):
    def test_allowed_sections_are_the_intake_forms(self):
        text = TRANSFORM.read_text(encoding='utf-8')
        for name in sections.INTAKE_SECTIONS - {'farmer_email'}:
            self.assertIn(f'"{name}"', text)

    def test_an_email_in_the_email_section_is_kept_on_the_identity_row(self):
        value = message()
        value['sections']['farmer_email'] = [{'email': 'farmer@example.org'}]
        out = prepare(value, no_household)
        self.assertNotIn('farmer_email', out)
        self.assertEqual(out['farmer_identity'][0]['email'], 'farmer@example.org')

    def test_lands_get_new_ids_and_children_are_left_to_the_farmer(self):
        out = prepare(message(), no_household)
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
        out = prepare(value, no_household)
        self.assertNotIn('link_internal_record_id', out['farmer_household_lookup'][0])
        self.assertNotEqual(out['farmer_lands'][0]['internal_record_id'], 'chosen')

    def test_unknown_section_is_refused(self):
        value = message()
        value['sections']['g2p_anything'] = [{}]
        with self.assertRaisesRegex(ValueError, 'unknown sections'):
            prepare(value, no_household)

    def test_child_of_a_foreign_land_is_refused(self):
        value = message()
        value['sections']['farmer_crops_intake'][0]['link_land_ref'] = 'land-9'
        with self.assertRaisesRegex(ValueError, 'names no land'):
            prepare(value, no_household)

    def test_member_joins_the_heads_household(self):
        asked = []
        out = prepare(message(head_household_id='HH-1'),
                      lambda household, source: asked.append((household, source)) or household)
        self.assertEqual(out['farmer_household_lookup'][0]['link_internal_record_id'], 'HH-1')
        self.assertEqual(asked, [('HH-1', 'PULA')], 'the head is looked up for this source')

    def test_member_cannot_also_enter_a_household(self):
        value = message(head_household_id='HH-1')
        value['sections']['hh_members'] = [{'is_head': True}]
        with self.assertRaisesRegex(ValueError, 'cannot enter a new one'):
            prepare(value, lambda household, source: 'h')

    def test_source_is_the_identity_rows_and_must_be_a_connector(self):
        self.assertEqual(sections.prepare_sections(message(), no_household)[1], 'PULA')
        for source in (None, '', 'ODK', 'NRLAIS', ['PULA']):
            value = message()
            value['sections']['farmer_identity'] = [{'import_source': source}]
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, 'import_source'):
                prepare(value, no_household)
        value = message()
        del value['sections']['farmer_identity']
        with self.assertRaisesRegex(ValueError, 'import_source'):
            prepare(value, no_household)

    def test_malformed_rows_are_refused_not_crashed(self):
        for section, rows in (('farmer_identity', 'x'), ('farmer_identity', ['x']), ('farmer_identity', [None]),
                              ('farmer_identity', [[1, 2]]), ('farmer_lands', {'land_ref': 'a'}),
                              ('farmer_household_lookup', [5])):
            value = message()
            value['sections'][section] = rows
            with self.subTest(section=section, rows=rows), self.assertRaises(ValueError):
                prepare(value, no_household)

    def test_malformed_payloads_are_refused(self):
        for value in (None, [], 'x', {'sections': ['farmer_identity']}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                prepare(value, no_household)

    def test_unhashable_or_long_land_refs_are_refused(self):
        for ref in (['land-1'], {'a': 1}, 7, 'x' * 101):
            value = message()
            value['sections']['farmer_lands'][0]['land_ref'] = ref
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, 'own land_ref'):
                prepare(value, no_household)
            value = message()
            value['sections']['farmer_crops_intake'][0]['link_land_ref'] = ref
            with self.subTest(link=ref), self.assertRaisesRegex(ValueError, 'names no land'):
                prepare(value, no_household)

    def test_bad_head_household_id_is_refused(self):
        for head in ([1], {'id': 1}, True, 7, '', 'x' * 101):
            with self.subTest(head=head), self.assertRaisesRegex(ValueError, 'head_household_id'):
                prepare(message(head_household_id=head), lambda household, source: 'h')

    def test_rows_per_section_are_bounded(self):
        value = message()
        value['sections']['farmer_phones'] = [{}] * (sections.MAX_ROWS + 1)
        with self.assertRaisesRegex(ValueError, 'at most'):
            prepare(value, no_household)
        value = message()
        value['sections']['farmer_lands'] = [{'land_ref': f'l{n}'} for n in range(sections.MAX_LANDS + 1)]
        value['sections']['farmer_crops_intake'] = []
        value['sections']['farmer_farm_inputs_intake'] = []
        with self.assertRaisesRegex(ValueError, 'at most'):
            prepare(value, no_household)
        value['sections']['farmer_lands'].pop()
        self.assertEqual(len(prepare(value, no_household)['farmer_lands']), sections.MAX_LANDS)

    def test_missing_sections_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'sections are missing'):
            prepare({'pula_id': 'ET-1'}, no_household)


class PulaDocumentTests(unittest.TestCase):
    """The connector's inline files are stored with the core document handler."""

    def setUp(self):
        from unittest.mock import MagicMock, patch

        self.handler = MagicMock()
        self.handler.upload.return_value = 'store-1'
        for target, value in (('openg2p_registry_core.helpers.document.get_document_handler', lambda: self.handler),
                              ('openg2p_registry_core.helpers.file_validation_profiles.'
                               'get_upload_validation_profile', lambda *a, **k: None)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.session = new_farmer_session()

    def test_a_file_becomes_a_registry_document_of_the_connector(self):
        import base64

        from openg2p_registry_core.models import G2PRegistryDocument
        from openg2p_registry_core.models.enum import DocumentBucket

        photo = {'__type': 'File', 'name': 'farmer.jpg', 'type': 'image/jpeg',
                 'data': base64.b64encode(b'jpeg-bytes').decode()}
        value = message()
        value['sections']['farmer_photo'] = [{'record_image_document_id': photo}]
        out = sections.G2PDciFarmerCreateEnricherService().enrich(value, self.session)

        self.assertNotIn('farmer_photo', out['oan_intake_sections'])
        stored = out['oan_intake_sections']['farmer_identity'][0]['record_image_document_id']
        upload = self.handler.upload.call_args.kwargs
        self.assertEqual(upload['data'].read(), b'jpeg-bytes')
        self.assertEqual(upload['bucket'], DocumentBucket.DOCUMENTS)
        self.assertEqual(upload['content_type'], 'image/jpeg')
        row = self.session.add.call_args.args[0]
        self.assertIsInstance(row, G2PRegistryDocument)
        self.assertEqual((row.document_id, row.document_store_id, row.source_filename, row.created_by),
                         (stored, 'store-1', 'farmer.jpg', 'Pula Integration'))
        self.session.commit.assert_not_called()

    def test_an_unreadable_or_empty_file_is_refused(self):
        for data in ('not base64!', ''):
            with self.assertRaisesRegex(ValueError, 'Intake attachment'):
                sections.store_document({'__type': 'File', 'data': data}, self.session, 'Pula Integration')
        self.handler.upload.assert_not_called()

    def test_the_enricher_does_not_use_the_odk_enricher(self):
        text = Path(sections.__file__).read_text(encoding='utf-8')
        self.assertNotIn('odk.enricher', text)
        self.assertNotIn('from ...odk', text)


if __name__ == '__main__':
    unittest.main()
