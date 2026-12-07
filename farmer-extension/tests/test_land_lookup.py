"""NRLAIS land data in the intake (land_lookup.py), against the land service's own examples.

The rules under test are oan-land-api-integration docs/enricher-guide.md: never raise,
merge only the contract's keys, treat anything but a 200 as "all pending", one call.
"""
import copy
import importlib.util
import json
import logging
import unittest
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'land_lookup', ROOT / 'src/openg2p_registry_farmer_extension/land_lookup.py')
land_lookup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(land_lookup)
EXAMPLES = Path(__file__).resolve().parent / 'land_lookup_examples'

L1 = '0f8b3c1e-5a2d-4e7f-9b6c-1d2e3f4a5b6c'
L2 = '7a1d9e4b-2c3f-4a5b-8e6d-9f0a1b2c3d4e'
ENV = {'OAN_LAND_LOOKUP_ENABLED': 'true', 'OAN_LAND_LOOKUP_URL': 'http://land.test/',
       'OAN_LAND_LOOKUP_API_KEY': 'k-123', 'OAN_LAND_LOOKUP_BUDGET_MS': '8000'}
WOREDA = json.dumps({'hierarchy': [{'level_mnemonic': 'REGION', 'level_value_id': 'ET04'},
                                   {'level_mnemonic': 'WOREDA', 'level_value_id': 'ET040712'}]})


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


def sections(first='OR/07/06/0001', second='OR/07/06/0002'):
    return {
        'farmer_identity': [{'odk_farmer_id': 'ODK-FRM-000123'}],
        'farmer_location': [{'latitude': 8.5, 'longitude': 39.1, 'geo_code_hierarchy_json': WOREDA}],
        'farmer_lands': [
            {'internal_record_id': L1, 'land_id': first, 'land_size': 0.5, 'unit': 'HECTARE',
             'land_ownership_type': 'OWNER'},
            {'internal_record_id': L2, 'land_id': second, 'land_size': 0.25, 'unit': 'HECTARE'},
        ],
    }


class Stub:
    """The land service: answers every call with one canned response, and records it."""

    def __init__(self, status=200, body=None, raw=None, error=None):
        self.status, self.body, self.raw, self.error = status, body, raw, error
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        if self.raw is not None:
            return httpx.Response(self.status, content=self.raw)
        return httpx.Response(self.status, json=self.body)

    def transport(self):
        return httpx.MockTransport(self)

    def sent(self):
        return json.loads(self.requests[0].content)


def run(stub, value=None, env=ENV, source='ODK', message='odk-uuid:1'):
    value = sections() if value is None else value
    out = land_lookup.enrich_lands(value, source, message, env=env, transport=stub.transport())
    return out


class RequestTests(unittest.TestCase):
    def test_one_call_with_every_land_that_has_a_land_id(self):
        stub = Stub(body=example('05-all-pending.response.json'))
        value = sections()
        value['farmer_lands'].append({'internal_record_id': 'x', 'land_id': '  '})
        run(stub, value)
        self.assertEqual(len(stub.requests), 1)
        request = stub.requests[0]
        self.assertEqual(str(request.url), 'http://land.test/v1/lookups')
        self.assertEqual(request.headers['X-API-Key'], 'k-123')
        body = stub.sent()
        self.assertEqual(body['lands'], [{'land_internal_record_id': L1, 'land_id': 'OR/07/06/0001'},
                                         {'land_internal_record_id': L2, 'land_id': 'OR/07/06/0002'}])
        self.assertEqual(body['source'], 'ODK')
        self.assertEqual(body['ingest_message_id'], 'odk-uuid:1')
        self.assertEqual(body['budget_ms'], 8000)
        self.assertEqual(body['farmer'], {'source_farmer_id': 'ODK-FRM-000123', 'woreda_code': 'ET040712'})

    def test_land_id_is_trimmed_and_pula_id_names_the_farmer(self):
        stub = Stub(body=example('05-all-pending.response.json'))
        value = sections(first=' AM-ADJ-1 ')
        value['farmer_identity'] = [{'pula_id': 'PULA-FARM-88412'}]
        run(stub, value, source='PULA')
        body = stub.sent()
        self.assertEqual(body['lands'][0]['land_id'], 'AM-ADJ-1')
        self.assertEqual(body['farmer']['source_farmer_id'], 'PULA-FARM-88412')
        self.assertEqual(body['source'], 'PULA')

    def test_budget_is_capped_and_the_client_waits_two_seconds_longer(self):
        self.assertEqual(land_lookup._budget({'OAN_LAND_LOOKUP_BUDGET_MS': '60000'}), 15000)
        self.assertEqual(land_lookup._budget({'OAN_LAND_LOOKUP_BUDGET_MS': '10'}), 1000)
        self.assertEqual(land_lookup._budget({'OAN_LAND_LOOKUP_BUDGET_MS': 'soon'}), 8000)
        stub = Stub(body=example('05-all-pending.response.json'))
        run(stub)
        self.assertEqual(stub.requests[0].extensions['timeout']['read'], 10.0)

    def test_at_most_twenty_lands(self):
        stub = Stub(body={'results': [], 'farmer_fields': None})
        value = sections()
        value['farmer_lands'] = [{'internal_record_id': f'id-{n}', 'land_id': f'L{n}'} for n in range(23)]
        with self.assertLogs('oan-land-lookup', logging.WARNING):
            run(stub, value)
        self.assertEqual(len(stub.sent()['lands']), 20)

    def test_no_call_when_off_or_nothing_to_look_up(self):
        for env, value in ((dict(ENV, OAN_LAND_LOOKUP_ENABLED='false'), sections()),
                           ({}, sections()),
                           (ENV, sections(first='', second=None)),
                           (ENV, {'farmer_lands': []}),
                           (ENV, {})):
            stub = Stub(body={})
            before = copy.deepcopy(value)
            self.assertEqual(run(stub, value, env=env), before)
            self.assertEqual(stub.requests, [])

    def test_enabled_without_url_or_key_logs_and_changes_nothing(self):
        stub = Stub(body={})
        with self.assertLogs('oan-land-lookup', logging.ERROR):
            out = run(stub, env={'OAN_LAND_LOOKUP_ENABLED': 'true'})
        self.assertEqual(out, sections())
        self.assertEqual(stub.requests, [])


class ResponseTests(unittest.TestCase):
    def test_found_land_takes_nrlais_fields_and_the_farmer_takes_its_centre(self):
        answer = example('01-odk-two-lands.response.json')
        out = run(Stub(body=answer))
        first, second = out['farmer_lands']
        expected = answer['results'][0]['land_fields']
        for key, value in expected.items():
            self.assertEqual(first[key], value)
        self.assertEqual(first['shape_coordinates_json']['type'], 'Polygon')
        self.assertEqual(first['land_ownership_type'], 'OWNER')  # untouched keys stay
        self.assertEqual(second, sections()['farmer_lands'][1])  # pending: unchanged
        location = out['farmer_location'][0]
        # the GPS point from the form stays, even if the service sends the parcel centre
        self.assertEqual((location['latitude'], location['longitude'], location['is_orphan']),
                         (8.5, 39.1, True))
        self.assertEqual(location['geo_code_hierarchy_json'], WOREDA)

    def test_multipolygon_keeps_every_part(self):
        answer = example('02-pula-multipolygon.response.json')
        value = sections()
        value['farmer_lands'] = [{'internal_record_id': 'b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e',
                                  'land_id': 'AM-ADJ-2231-0098'}]
        out = run(Stub(body=answer), value, source='PULA')
        shape = out['farmer_lands'][0]['shape_coordinates_json']
        self.assertEqual(shape['type'], 'MultiPolygon')
        self.assertEqual(len(shape['coordinates']), 2)
        self.assertEqual(out['farmer_lands'][0]['shape_type'], 'MULTIPOLYGON')

    def test_not_found_sets_only_the_status(self):
        answer = example('03-not-found.response.json')
        value = sections()
        value['farmer_lands'] = [{'internal_record_id': 'c4e5f6a7-b8c9-4d0e-8f1a-2b3c4d5e6f70',
                                  'land_id': 'OR/99/99/9999', 'land_size': 0.5, 'unit': 'HECTARE'}]
        out = run(Stub(body=answer), value)
        land = out['farmer_lands'][0]
        self.assertEqual(land['nrlais_status'], 'invalid')
        self.assertEqual((land['land_size'], land['unit']), (0.5, 'HECTARE'))
        self.assertEqual(out['farmer_location'], sections()['farmer_location'])

    def test_partial_land_keeps_the_enumerators_area(self):
        answer = example('04-partial-and-cached.response.json')
        out = run(Stub(body=answer), sections(first='OR/07/06/0003', second='OR/07/06/0001'))
        first, second = out['farmer_lands']
        self.assertEqual((first['land_size'], first['unit']), (0.5, 'HECTARE'))
        self.assertIn('shape_coordinates_json', first)
        self.assertEqual((second['land_size'], second['unit']), ('1250', 'SQUARE_METER'))

    def test_results_are_matched_by_id_not_position(self):
        answer = example('01-odk-two-lands.response.json')
        answer['results'].reverse()
        out = run(Stub(body=answer))
        self.assertEqual(out['farmer_lands'][0]['shape_type'], 'POLYGON')
        self.assertNotIn('shape_type', out['farmer_lands'][1])

    def test_keys_outside_the_contract_are_never_merged(self):
        answer = example('01-odk-two-lands.response.json')
        answer['results'][0]['land_fields'].update({'land_id': 'HIJACK', 'internal_record_id': 'x',
                                                    'link_internal_record_id': 'y'})
        answer['farmer_fields']['functional_record_id'] = 'FR-1'
        out = run(Stub(body=answer))
        self.assertEqual(out['farmer_lands'][0]['land_id'], 'OR/07/06/0001')
        self.assertEqual(out['farmer_lands'][0]['internal_record_id'], L1)
        self.assertNotIn('link_internal_record_id', out['farmer_lands'][0])
        self.assertNotIn('functional_record_id', out['farmer_location'][0])

    def test_location_row_is_added_when_missing(self):
        value = sections()
        del value['farmer_location']
        value['farmer_identity'] = []
        out = run(Stub(body=example('01-odk-two-lands.response.json')), value)
        self.assertEqual(out['farmer_location'], [{'is_orphan': True}])

    def test_all_pending_changes_nothing(self):
        out = run(Stub(body=example('05-all-pending.response.json')))
        self.assertEqual(out, sections())


class FailureTests(unittest.TestCase):
    """Rule 1: whatever the service does, the intake goes on unchanged."""

    def assert_unchanged(self, stub, level=logging.WARNING):
        with self.assertLogs('oan-land-lookup', level):
            out = run(stub)
        self.assertEqual(out, sections())
        self.assertEqual(len(stub.requests), 1)  # never retried

    def test_bad_request_and_wrong_key_are_errors(self):
        self.assert_unchanged(Stub(400, example('06-invalid.response.json')), logging.ERROR)
        self.assert_unchanged(Stub(401, {'error': 'unauthorized', 'detail': 'missing or invalid X-API-Key'}),
                              logging.ERROR)

    def test_unavailable_too_many_and_server_errors(self):
        for status in (413, 500, 502, 503):
            self.assert_unchanged(Stub(status, {'error': 'unavailable', 'detail': 'down'}))

    def test_timeout_and_refused_connection(self):
        self.assert_unchanged(Stub(error=httpx.ReadTimeout('slow')))
        self.assert_unchanged(Stub(error=httpx.ConnectError('refused')))

    def test_a_200_that_is_not_json(self):
        self.assert_unchanged(Stub(raw=b'<html>gateway</html>'))

    def test_a_200_of_the_wrong_shape(self):
        for body in ([], {'results': 'x'}, {'results': [None, 5]}, {'farmer_fields': 'x'}):
            stub = Stub(body=body)
            out = run(stub)  # may log or not; must not raise or corrupt
            self.assertEqual([land['land_id'] for land in out['farmer_lands']], ['OR/07/06/0001', 'OR/07/06/0002'])


class MessageIdTests(unittest.TestCase):
    def test_message_id_from_the_envelope(self):
        self.assertEqual(land_lookup.message_id_of({'ingest_message_id': 'a'}), 'a')
        self.assertEqual(land_lookup.message_id_of({'message_id': 'b'}), 'b')
        self.assertEqual(land_lookup.message_id_of({'header': {'message_id': 'c'}}), 'c')
        self.assertIsNone(land_lookup.message_id_of({'payload': {}}))
        self.assertIsNone(land_lookup.message_id_of(None))


class EnricherWiringTests(unittest.TestCase):
    """Both intake enrichers call the lookup once their sections exist, and nowhere else."""

    def test_odk_and_pula_enrichers_call_it_after_building_sections(self):
        src = ROOT / 'src/openg2p_registry_farmer_extension'
        odk = (src / 'odk/enricher.py').read_text(encoding='utf-8')
        pula = (src / 'pula/enricher.py').read_text(encoding='utf-8')
        self.assertLess(odk.index('intake_sections(raw)'),
                        odk.index('enrich_lands(raw["oan_intake_sections"], "ODK"'))
        self.assertLess(pula.index('prepare(raw, household_of)'), pula.index('enrich_lands(sections, "PULA"'))
        self.assertLess(pula.index('enrich_lands(sections, "PULA"'), pula.index('replace_files(sections'))


if __name__ == '__main__':
    unittest.main()
