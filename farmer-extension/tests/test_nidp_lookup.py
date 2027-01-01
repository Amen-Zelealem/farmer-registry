"""Tests for fayda_data_enrichment.enrich_fayda against a stub NIDP getDataById."""
import copy
import importlib.util
import json
import logging
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import httpx

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'fayda_data_enrichment',
    ROOT / 'src/openg2p_registry_farmer_extension/external_integrations/nidp/fayda_data_enrichment.py')
fayda_data_enrichment = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fayda_data_enrichment)

FIN, FAN, RID = '123456789012', '1234567890123456', '1' * 29
URL = 'http://nidp.test/getDataById'
ENV = {'OAN_NIDP_LOOKUP_ENABLED': 'true', 'OAN_NIDP_GET_DATA_BY_ID_URL': URL,
       'OAN_NIDP_LOOKUP_MAX_RETRIES': '2', 'OAN_NIDP_LOOKUP_RETRY_DELAY_SECONDS': '1.5'}
TODAY = date(2026, 12, 12)
DATA = {
    'fullName': [{'language': 'eng', 'value': 'Abebe Kebede Alemu'},
                 {'language': 'amh', 'value': 'አበበ ከበደ አለሙ'}],
    'gender': [{'language': 'eng', 'value': 'Male'}, {'language': 'amh', 'value': 'ወንድ'}],
    'dateOfBirth': '1990/01/02', 'fan': FAN, 'photo': 'aGk=',
}


def answer(status='PROCESSED', data=DATA, message='ok', id_=FIN, error=None):
    entry = {'id': id_, 'status': status, 'message': message, 'data': copy.deepcopy(data)}
    return {'id': 'openg2p', 'version': 'v1', 'response': None if error else [entry], 'error': error}


def sections():
    return {
        'farmer_household_lookup': [{'is_household_head': True}],
        'farmer_identity': [{'fin': FIN, 'pula_id': 'P1', 'fayda_validated': True, 'fin_status': 'valid'}],
        'farmer_personal_details': [{'first_name': 'Abe', 'last_name': 'A', 'gender': 'Female', 'language_spoken': 'Oromo',
                                     'birth_date': '1980-01-01', 'birth_date_ec': '1972-04-22',
                                     'estimated_age': 46}],
        'farmer_photo': [{}],
        'household_information': [{'household_head': 'Abe A', 'size_of_group': 2,
                                   'number_of_male_members': 0, 'number_of_female_members': 2}],
        'hh_members': [{'first_name': 'Abe', 'gender': 'Female', 'is_head': True, 'estimated_age': 46},
                       {'first_name': 'Sara', 'gender': 'Female', 'is_head': False}],
    }


class Stub:
    """Answers with each (status, body) or exception in turn; the last one repeats."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request):
        self.requests.append(request)
        reply = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(reply[0], json=reply[1])


class NidpLookupTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.slept = []

    def run_lookup(self, *answers, value=None, env=ENV, store=lambda photo: 'doc-1', held_by=None):
        self.stub = Stub(*answers)
        self.stored = []

        def keep(photo):
            self.stored.append(photo)
            return store(photo)
        return fayda_data_enrichment.enrich_fayda(
            sections() if value is None else value, store=keep, held_by=held_by, env=env,
            transport=httpx.MockTransport(self.stub), sleep=self.slept.append, today=TODAY)

    def identity(self, *answers, **kwargs):
        return self.run_lookup(*answers, **kwargs)['farmer_identity'][0]

    def test_off_by_default_changes_nothing(self):
        self.assertEqual(self.run_lookup((200, answer()), env={}), sections())
        self.assertEqual(self.stub.requests, [])

    def test_request_is_getdatabyid(self):
        self.run_lookup((200, answer()), env={**ENV, 'OAN_NIDP_CALLER_ID': 'ati'})
        [request] = self.stub.requests
        self.assertEqual(str(request.url), URL)
        body = json.loads(request.content)
        self.assertEqual((body['id'], body['version'], body['request']), ('ati', 'v1', [{'id': FIN}]))
        self.assertTrue(body['requestTime'].endswith('Z'))

    def test_verified_details_are_written(self):
        result = self.run_lookup((200, answer()))
        self.assertEqual(result['farmer_identity'], [{
            'fin': FIN, 'pula_id': 'P1', 'foundational_id': FAN, 'has_national_id': True,
            'fayda_validated': True, 'fayda_response': 'PROCESSED', 'foundational_id_status': 'valid',
            'foundational_id_expiry_date': '2027-12-12', 'fin_status': 'valid', 'fin_description': 'ok',
            'fin_validated': True, 'fin_response': 'PROCESSED',
            'enrichment_status': 'COMPLETED', 'enrichment_remark': 'Fayda: verified',
            'record_image_document_id': 'doc-1'}])
        self.assertEqual(result['farmer_personal_details'], [{
            'first_name': 'Abebe', 'middle_name': 'Kebede', 'last_name': 'Alemu',
            'first_name_amharic': 'አበበ', 'father_name_amharic': 'ከበደ', 'grandfather_name_amharic': 'አለሙ',
            'gender': 'Male', 'birth_date': '1990-01-02', 'language_spoken': 'Oromo'}])
        self.assertEqual(self.stored, [{'name': 'fayda_photo.jpg', 'type': 'image/jpeg', 'data': 'aGk='}])

    def test_amharic_speaker_gets_local_names(self):
        value = sections()
        value['farmer_personal_details'][0]['language_spoken'] = 'Amharic'
        personal = self.run_lookup((200, answer()), value=value)['farmer_personal_details'][0]
        self.assertEqual((personal['first_name_local'], personal['last_name_local'],
                          personal['local_name_from_fayda']), ('አበበ', 'አለሙ', True))

    def test_head_is_updated_in_the_household_too(self):
        result = self.run_lookup((200, answer()))
        self.assertEqual(result['hh_members'][0]['first_name'], 'Abebe')
        self.assertNotIn('estimated_age', result['hh_members'][0])
        self.assertEqual(result['hh_members'][1]['first_name'], 'Sara')
        self.assertEqual(result['household_information'], [{
            'household_head': 'Abebe Kebede Alemu', 'size_of_group': 2,
            'number_of_male_members': 1, 'number_of_female_members': 1}])

    def test_household_counts_read_pula_gender_codes(self):
        value = sections()
        for row in value['hh_members']:
            row['gender'] = {'Female': 'FEMALE', 'Male': 'MALE'}.get(row.get('gender'), row.get('gender'))
        value['hh_members'][1]['gender'] = 'FEMALE'
        household = self.run_lookup((200, answer()), value=value)['household_information'][0]
        self.assertEqual((household['number_of_male_members'], household['number_of_female_members']), (1, 1))

    def test_photo_already_taken_is_kept(self):
        value = sections()
        value['farmer_photo'] = [{'record_image_document_id': 'mine'}]
        self.assertEqual(self.run_lookup((200, answer()), value=value)['farmer_photo'],
                         [{'record_image_document_id': 'mine'}])

    def test_photo_problem_keeps_the_details(self):
        def broken(photo):
            raise OSError('storage down')
        result = self.run_lookup((200, answer()), store=broken)
        self.assertEqual(result['farmer_identity'][0]['enrichment_status'], 'COMPLETED')
        self.assertNotIn('record_image_document_id', result['farmer_photo'][0])

    def test_name_the_form_refuses_is_left_as_typed(self):
        data = copy.deepcopy(DATA)
        data['fullName'][0]['value'] = 'Abebe2 Kebede Alemu'
        result = self.run_lookup((200, answer(data=data)))
        self.assertEqual(result['farmer_personal_details'][0]['first_name'], 'Abe')

    def test_rejected_is_written_and_left_for_the_service(self):
        for status in ('REJECTED', 'FAILED', None):
            result = self.run_lookup((200, answer(status, data=None, message='nope')))
            self.assertEqual(len(self.stub.requests), 1)
            identity = result['farmer_identity'][0]
            self.assertEqual({k: identity[k] for k in ('fayda_validated', 'fayda_response', 'fin_status',
                                                       'fin_description', 'enrichment_status')},
                             {'fayda_validated': False, 'fayda_response': status or 'NO_STATUS',
                              'fin_status': 'invalid', 'fin_description': 'nope', 'enrichment_status': 'FAILED'})
            self.assertNotIn('foundational_id', identity)
            self.assertNotIn('foundational_id_status', identity)
            self.assertIn('to be retried (nope)', identity['enrichment_remark'])
            self.assertEqual(result['farmer_personal_details'], sections()['farmer_personal_details'])

    def test_processed_without_data_is_invalid(self):
        identity = self.identity((200, answer(data=None, message='no data')))
        self.assertEqual((identity['fayda_response'], identity['fin_status']), ('PROCESSED', 'invalid'))

    def test_bad_fan_in_the_answer_is_invalid(self):
        identity = self.identity((200, answer(data={**DATA, 'fan': '123'})))
        self.assertEqual((identity['fin_status'], identity['fayda_validated']), ('invalid', False))
        self.assertNotIn('foundational_id', identity)

    def test_incomplete_answer_writes_no_details(self):
        result = self.run_lookup((200, answer(data={**DATA, 'photo': ''})))
        identity = result['farmer_identity'][0]
        self.assertEqual((identity['fayda_validated'], identity['fayda_response']), (False, 'PROCESSED'))
        self.assertIn('incomplete, to be retried (missing photo)', identity['enrichment_remark'])
        self.assertNotIn('fin_status', identity)
        self.assertEqual(result['farmer_personal_details'], sections()['farmer_personal_details'])
        self.assertEqual(self.stored, [])

    def test_processing_is_left_for_the_service(self):
        identity = self.identity((200, answer('PROCESSING', data=None)))
        self.assertEqual((identity['fayda_response'], identity['enrichment_status']), ('PROCESSING', 'FAILED'))
        self.assertNotIn('fin_status', identity)

    def test_fan_held_by_another_farmer_is_not_written(self):
        result = self.run_lookup((200, answer()), held_by={FAN: 'registered:R-1'}.get)
        identity = result['farmer_identity'][0]
        self.assertEqual((identity['fayda_validated'], identity['fayda_response']), (False, 'PROCESSED'))
        self.assertNotIn('foundational_id', identity)
        self.assertIn('FAN already held by registered:R-1', identity['enrichment_remark'])
        self.assertEqual(result['farmer_personal_details'], sections()['farmer_personal_details'])

    def test_fan_sent_is_not_checked_for_holders(self):
        # The same FAN on a registered farmer is the same farmer: classification makes it an update.
        identity = self.identity((200, answer(id_=FAN)), value={'farmer_identity': [{'foundational_id': FAN}]},
                                 held_by={FAN: 'registered:R-1'}.get)
        self.assertIs(identity['fayda_validated'], True)

    def test_retry_then_success(self):
        result = self.run_lookup((503, {}), httpx.ReadTimeout('slow'), (200, answer()))
        self.assertEqual(len(self.stub.requests), 3)
        self.assertEqual(self.slept, [1.5, 1.5])
        self.assertTrue(result['farmer_identity'][0]['fayda_validated'])

    def test_gives_up_and_leaves_it_for_the_service(self):
        result = self.run_lookup((503, {}))
        self.assertEqual(len(self.stub.requests), 3)
        identity = result['farmer_identity'][0]
        self.assertEqual((identity['fayda_validated'], identity['fayda_response']), (False, 'NIDP_ERROR'))
        self.assertNotIn('fin_status', identity)  # the sender's own claim
        self.assertEqual(identity['enrichment_status'], 'FAILED')
        self.assertIn('3 attempts', identity['enrichment_remark'])
        self.assertEqual(result['farmer_personal_details'], sections()['farmer_personal_details'])

    def test_no_retries_when_set_to_zero(self):
        self.run_lookup((503, {}), env={**ENV, 'OAN_NIDP_LOOKUP_MAX_RETRIES': '0'})
        self.assertEqual((len(self.stub.requests), self.slept), (1, []))

    def test_refusals_are_not_retried(self):
        for reply in ((401, {}), (200, answer(error='Request forbidden for caller id.'))):
            identity = self.identity(reply)
            self.assertEqual(len(self.stub.requests), 1)
            self.assertEqual((identity['fayda_response'], identity['enrichment_status']), ('NIDP_ERROR', 'FAILED'))

    def test_odd_answers_never_raise(self):
        for body in ([], {}, {'response': 'x'}, None, answer(id_='999999999999')):
            identity = self.identity((200, body))
            self.assertEqual((identity['fayda_response'], identity['enrichment_status']), ('NIDP_ERROR', 'FAILED'))

    def test_unset_url_is_left_for_the_service(self):
        identity = self.identity((200, answer()), env={'OAN_NIDP_LOOKUP_ENABLED': 'true'})
        self.assertEqual((len(self.stub.requests), identity['fayda_response']), (0, 'NIDP_ERROR'))

    def test_bad_format_is_not_sent(self):
        identity = self.identity((200, answer()), value={'farmer_identity': [{'fin': '12AB'}]})
        self.assertEqual((len(self.stub.requests), identity['fayda_response']), (0, 'BAD_FORMAT'))

    def test_no_id_asks_nothing_and_rid_is_used(self):
        self.run_lookup((200, answer()), value={'farmer_identity': [{}]})
        self.assertEqual(self.stub.requests, [])
        identity = self.identity((200, answer(id_=RID)), value={'farmer_identity': [{'rid': RID}]})
        self.assertEqual(json.loads(self.stub.requests[0].content)['request'], [{'id': RID}])
        self.assertEqual((identity['rid_status'], identity['foundational_id']), ('valid', FAN))
        self.assertEqual((identity['rid_validated'], identity['rid_response']), (True, 'PROCESSED'))
        self.assertNotIn('fin', identity)

    def test_a_rid_check_is_the_rids_own_result_too(self):
        identity = self.identity((200, answer('REJECTED', data=None, message='nope', id_=RID)),
                                 value={'farmer_identity': [{'rid': RID}]})
        self.assertEqual({k: identity[k] for k in ('rid_validated', 'rid_response', 'rid_status', 'rid_description')},
                         {'rid_validated': False, 'rid_response': 'REJECTED', 'rid_status': 'invalid',
                          'rid_description': 'nope'})
        unanswered = self.identity(httpx.ConnectError('down'), value={'farmer_identity': [{'rid': RID}]})
        self.assertEqual((unanswered['rid_validated'], unanswered['rid_response']), (False, 'NIDP_ERROR'))

    def test_the_fan_is_asked_before_the_fin(self):
        identity = self.identity((200, answer('REJECTED', data=None, message='nope', id_=FAN)),
                                 value={'farmer_identity': [{'fin': FIN, 'foundational_id': FAN}]})
        self.assertEqual(json.loads(self.stub.requests[0].content)['request'], [{'id': FAN}])
        self.assertEqual((identity['foundational_id_status'], identity['foundational_id_description']),
                         ('invalid', 'nope'))

    def test_the_holder_of_a_fan_is_asked_for_with_no_farmer_left_out(self):
        session = MagicMock()
        session.execute.return_value.scalar.return_value = 'registered:R1'
        self.assertEqual(fayda_data_enrichment.fayda_id_holder(session)(FAN), 'registered:R1')
        statement, values = session.execute.call_args.args
        self.assertEqual(statement.text, fayda_data_enrichment.HOLDER_SQL)
        self.assertEqual(values, {'value': FAN, 'record': '', 'submission': ''})


if __name__ == '__main__':
    unittest.main()
