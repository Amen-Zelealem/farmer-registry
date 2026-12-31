"""A connector's sections (Pula's today) before they reach the intake form."""
from pathlib import Path
import unittest

from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
from openg2p_registry_farmer_extension.external_integrations.pula import sections as pula_sections
from openg2p_registry_farmer_extension.external_integrations.pula import updates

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
    return pula_sections.prepare_sections(raw, household_of)[0]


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
        for name in pula_sections.INTAKE_SECTIONS - {'farmer_email'}:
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
        self.assertEqual(pula_sections.prepare_sections(message(), no_household)[1], 'PULA')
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
        value['sections']['farmer_phones'] = [{}] * (pula_sections.MAX_ROWS + 1)
        with self.assertRaisesRegex(ValueError, 'at most'):
            prepare(value, no_household)
        value = message()
        value['sections']['farmer_lands'] = [{'land_ref': f'l{n}'} for n in range(pula_sections.MAX_LANDS + 1)]
        value['sections']['farmer_crops_intake'] = []
        value['sections']['farmer_farm_inputs_intake'] = []
        with self.assertRaisesRegex(ValueError, 'at most'):
            prepare(value, no_household)
        value['sections']['farmer_lands'].pop()
        self.assertEqual(len(prepare(value, no_household)['farmer_lands']), pula_sections.MAX_LANDS)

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


def update(**overrides):
    value = {'functional_record_id': 'FR-0000000001', 'import_source': 'PULA', 'section': 'farmer_phones',
             'sections': {'farmer_phones': [{'phone_number': '911000001', 'phone_type': 'primary'}]}}
    value.update(overrides)
    return value


class UpdateSectionsTests(unittest.TestCase):
    """G2PDciFarmerUpdateEnricherService: one section of one registered farmer, from any source."""

    def test_registered_update_refuses_legacy_id_before_lookup(self):
        from unittest.mock import MagicMock

        session = MagicMock()
        with self.assertRaisesRegex(ValueError, 'exactly 10 digits'):
            sections.G2PDciFarmerUpdateEnricherService().enrich(
                update(functional_record_id='FR-000000000001', pula_id='ET-1'), session)
        self.assertEqual(session.mock_calls, [])

    def test_registered_update_targets_the_matching_farmer(self):
        from unittest.mock import MagicMock

        session = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = ['farmer-1']
        session.execute.return_value.all.return_value = [('phone-1', '911000001')]
        result = sections.G2PDciFarmerUpdateEnricherService().enrich(update(), session)
        lookup = session.execute.call_args_list[0].args[0]
        self.assertIn('FR-0000000001', lookup.compile().params.values())
        self.assertEqual(result['oan_intake_sections']['farmer_phones'][0]['internal_record_id'], 'phone-1')

    def test_one_section_named_by_section(self):
        name, rows, source = updates.prepare_update(update())
        self.assertEqual((name, source), ('farmer_phones', 'PULA'))
        self.assertEqual(rows, [{'phone_number': '911000001', 'phone_type': 'primary'}])
        for bad in (update(section='farmer_email'),
                    update(sections={'farmer_phones': [{}], 'farmer_email': [{}]}),
                    update(sections={})):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'section'):
                updates.prepare_update(bad)

    def test_every_update_source_and_only_those(self):
        for source in ('PULA', 'NIDP', 'NRLAIS', 'pula'):
            self.assertEqual(updates.prepare_update(update(import_source=source))[2], source.upper())
        for source in (None, '', 'ODK', 'OTHER'):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, 'import_source'):
                updates.prepare_update(update(import_source=source))

    def test_household_and_land_children_are_not_updated_here(self):
        for name in ('farmer_household_lookup', 'household_information', 'hh_members',
                     'farmer_crops_intake', 'g2p_anything'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'may change'):
                updates.prepare_update(update(section=name, sections={name: [{}]}))

    def test_ids_and_actions_are_set_here_not_by_the_partner(self):
        value = update(sections={'farmer_phones': [{'phone_number': '9', 'internal_record_id': 'someone-elses',
                                                    'link_internal_record_id': 'x', 'edit_action': 'DELETE'}]})
        (row,) = updates.prepare_update(value)[1]
        self.assertEqual(row, {'phone_number': '9'})

    def test_a_known_phone_is_changed_and_a_new_one_added(self):
        rows = updates.match_child_rows('farmer_phones', [{'phone_number': '911'}, {'phone_number': '922'}],
                                         'FARMER', {'911': 'PHONE-1'})
        self.assertEqual(rows[0], {'phone_number': '911', 'internal_record_id': 'PHONE-1', 'edit_action': 'UPDATE'})
        self.assertEqual((rows[1]['edit_action'], rows[1]['link_internal_record_id']), ('ADD', 'FARMER'))
        self.assertNotIn(rows[1]['internal_record_id'], ('PHONE-1', 'FARMER'))

    def test_lands_match_on_land_id_and_another_land_id_is_added(self):
        rows = updates.match_child_rows('farmer_lands', [{'land_id': 'A'}, {'land_id': 'B'}], 'F', {'A': 'LAND-A'})
        self.assertEqual((rows[0]['internal_record_id'], rows[0]['edit_action']), ('LAND-A', 'UPDATE'))
        self.assertEqual((rows[1]['edit_action'], rows[1]['link_internal_record_id']), ('ADD', 'F'))

    def test_a_land_without_a_land_id_is_refused_not_added_on_each_update(self):
        for land in ({'land_size': 1}, {'land_id': ''}, {'land_id': None}):
            with self.assertRaisesRegex(ValueError, 'each row needs its land_id'):
                updates.match_child_rows('farmer_lands', [{'land_id': 'A'}, land], 'F', {'A': 'LAND-A'})

    def test_a_phone_needs_its_number_and_a_value_is_given_once(self):
        with self.assertRaisesRegex(ValueError, 'phone_number'):
            updates.match_child_rows('farmer_phones', [{'phone_type': 'primary'}], 'F', {})
        with self.assertRaisesRegex(ValueError, 'twice'):
            updates.match_child_rows('farmer_lands', [{'land_id': 'A'}, {'land_id': 'A'}], 'F', {})

    def test_actors_match_the_ingest_services(self):
        from openg2p_registry_farmer_extension.external_integrations.nidp.ingest import NIDP_ACTOR
        from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import NRLAIS_ACTOR
        self.assertEqual(updates.SOURCE_ACTORS['NIDP'], NIDP_ACTOR)
        self.assertEqual(updates.SOURCE_ACTORS['NRLAIS'], NRLAIS_ACTOR)

    def test_a_dci_update_record_goes_on_unchanged(self):
        from unittest.mock import MagicMock

        record = {'identifier': [{'identifier_type': 'FAN', 'identifier_value': '1000000000000001'}]}
        session = MagicMock()
        self.assertIs(sections.G2PDciFarmerUpdateEnricherService().enrich(record, session), record)
        session.execute.assert_not_called()

if __name__ == '__main__':
    unittest.main()
