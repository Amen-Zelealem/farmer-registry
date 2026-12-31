"""A Pula farmer is sent as new once."""
import base64
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy.dialects import postgresql

from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as enricher,
)
from openg2p_registry_farmer_extension.external_integrations.pula import sections as pula_sections
from openg2p_registry_farmer_extension.external_integrations.pula import known_farmer

PULA = pula_sections.CONNECTORS['PULA']


def message(pula_id='ET-1', **sections):
    return {'sections': {'farmer_identity': [{'pula_id': pula_id, 'import_source': 'PULA'}], **sections}}


class Session:
    """Answers each statement with the next of `found`."""

    def __init__(self, *found):
        self.found, self.statements = list(found), []

    def execute(self, statement):
        self.statements.append(statement)
        row = self.found.pop(0) if self.found else None
        return SimpleNamespace(first=lambda: row)

    def sql(self, index):
        """(SQL, bound values) of a statement, as PostgreSQL gets them."""
        compiled = self.statements[index].compile(dialect=postgresql.dialect())
        return str(compiled), list(compiled.params.values())


def lookups():
    """The three lookups for ET-1, none finding it."""
    session = Session()
    known_farmer.known_farmer(session, PULA, 'ET-1')
    return session


class PulaIdIsRequiredTests(unittest.TestCase):
    def test_the_identity_row_carries_the_pula_id(self):
        for pula_id in (None, '', '  ', 7, ['ET-1'], 'x' * (pula_sections.MAX_FARMER_ID + 1)):
            with self.subTest(pula_id=pula_id), self.assertRaisesRegex(ValueError, 'pula_id is required'):
                pula_sections.prepare_sections(message(pula_id), None)

    def test_a_pula_id_is_enough(self):
        for pula_id in ('ET-1', 'x' * pula_sections.MAX_FARMER_ID):
            sections, source = pula_sections.prepare_sections(message(pula_id), None)
            self.assertEqual((source, sections['farmer_identity'][0]['pula_id']), ('PULA', pula_id))


class KnownFarmerTests(unittest.TestCase):
    def test_a_new_pula_id_passes_after_three_lookups_under_a_lock(self):
        session = Session(None, None, None, None)
        enricher.refuse_known_farmer(session, PULA, 'ET-1')
        self.assertEqual(len(session.statements), 4)
        sql, values = session.sql(0)
        self.assertIn('pg_advisory_xact_lock', sql)
        self.assertEqual(set(values), {'farmer-source-id:pula_id', 'ET-1'})

    def test_a_registered_farmer_is_refused_by_its_record_id(self):
        for row, said in ((('FR-1', 'uuid-1'), 'registered as farmer FR-1'),
                          ((None, 'uuid-1'), 'registered as farmer uuid-1')):
            with self.subTest(row=row), self.assertRaisesRegex(
                    ValueError, f'pula_id ET-1 is already {said}; send a change to that farmer as an update'):
                enricher.refuse_known_farmer(Session(None, row), PULA, 'ET-1')

    def test_an_intake_in_hand_is_refused_by_its_reference(self):
        with self.assertRaisesRegex(ValueError, 'is already on intake APP-7'):
            enricher.refuse_known_farmer(Session(None, None, ('APP-7',)), PULA, 'ET-1')

    def test_a_message_on_its_way_to_an_intake_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'is already in message ingest-3, on its way to an intake'):
            enricher.refuse_known_farmer(Session(None, None, None, ('ingest-3',)), PULA, 'ET-1')

    def test_the_register_lookup_skips_archived_farmers_only(self):
        sql, values = lookups().sql(0)
        self.assertIn('FROM g2p_register_farmers', sql)
        self.assertIn('g2p_register_farmers.pula_id = ', sql)
        self.assertIn('g2p_register_farmers.record_status != ', sql)
        self.assertIn('ET-1', values)
        self.assertIn('ARCHIVED', values)

    def test_an_intake_holds_the_id_until_rejected_cancelled_or_in_the_register(self):
        sql, values = lookups().sql(1)
        self.assertIn('JOIN g2p_intake_form_farmers', sql)
        self.assertIn('g2p_intake_form_farmers.pula_id = ', sql)
        self.assertIn('approval_status NOT IN', sql)
        self.assertIn('register_ingest_process_status != ', sql)
        self.assertIn('ET-1', values)
        self.assertIn('PROCESSED', values)
        self.assertIn(['REJECTED', 'CANCELLED'], values)

    def test_a_waiting_message_is_one_of_the_source_not_yet_ingested(self):
        sql, values = lookups().sql(2)
        self.assertIn('incoming_classified_data.data_model_id = ', sql)
        self.assertIn('incoming_classified_data.ingestion_status IN', sql)
        self.assertIn('#>>', sql, 'the Pula ID is read from the enriched identity row')
        self.assertIn('pula_to_farmer_intake', values)
        self.assertIn(['PENDING', 'PROCESSING'], values)
        self.assertIn('ET-1', values)


class EnricherRefusesKnownFarmersTests(unittest.TestCase):
    def test_a_known_farmer_is_refused_before_any_file_is_stored(self):
        handler = MagicMock()
        photo = {'__type': 'File', 'name': 'farmer.jpg', 'type': 'image/jpeg',
                 'data': base64.b64encode(b'jpeg-bytes').decode()}
        session = MagicMock()
        session.execute.return_value.first.return_value = ('FR-1', 'uuid-1')
        with patch('openg2p_registry_core.helpers.document.get_document_handler', lambda: handler), \
                patch.object(enricher, 'enrich_land') as lands, patch.object(enricher, 'enrich_fayda') as fayda:
            with self.assertRaisesRegex(ValueError, 'already registered as farmer FR-1'):
                enricher.G2PDciFarmerCreateEnricherService().enrich(
                    message(farmer_photo=[{'record_image_document_id': photo}]), session)
        handler.upload.assert_not_called()
        session.add.assert_not_called()
        lands.assert_not_called()
        fayda.assert_not_called()

    def test_the_pula_id_of_the_identity_row_is_the_one_looked_up(self):
        with patch.object(enricher, 'refuse_known_farmer') as refuse, \
                patch.object(enricher, 'enrich_land'), patch.object(enricher, 'enrich_fayda'):
            out = enricher.G2PDciFarmerCreateEnricherService().enrich(message('ET-42'), MagicMock())
        session, connector, pula_id = refuse.call_args.args
        self.assertEqual((connector, pula_id), (PULA, 'ET-42'))
        self.assertEqual(out['actor'], 'Pula Integration')


if __name__ == '__main__':
    unittest.main()
