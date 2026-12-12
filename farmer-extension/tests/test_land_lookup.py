"""Tests for land_lookup.enrich_lands against a stub land service."""
import asyncio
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

L1 = '0f8b3c1e-5a2d-4e7f-9b6c-1d2e3f4a5b6c'
L2 = '7a1d9e4b-2c3f-4a5b-8e6d-9f0a1b2c3d4e'
ENV = {'OAN_LAND_LOOKUP_ENABLED': 'true', 'OAN_LAND_LOOKUP_URL': 'http://land.test/',
       'OAN_LAND_LOOKUP_API_KEY': 'k-123', 'OAN_LAND_LOOKUP_BUDGET_MS': '8000'}
WOREDA = json.dumps({'hierarchy': [{'level_mnemonic': 'REGION', 'level_value_id': 'ET04'},
                                   {'level_mnemonic': 'WOREDA', 'level_value_id': 'ET040712'}]})
POLYGON = {'type': 'Polygon', 'coordinates': [[[38.7, 9.0], [38.7001, 9.0], [38.7001, 9.0001], [38.7, 9.0001], [38.7, 9.0]]]}
FOUND_FIELDS = {
    'shape_type': 'POLYGON', 'shape_coordinates_json': POLYGON, 'land_size': '1250',
    'unit': 'SQUARE_METER', 'current_land_use': 'AGRICULTURAL', 'nrlais_status': 'valid',
    'nrlais_checked_at': '2026-12-02T08:15:04Z',
}
FOUND_TWO = {
    'results': [
        {'land_internal_record_id': L1, 'status': 'found', 'land_fields': FOUND_FIELDS},
        {'land_internal_record_id': L2, 'status': 'pending', 'land_fields': {}},
    ],
    'farmer_fields': {'latitude': '9.00005', 'longitude': '38.70005', 'is_orphan': True},
}
ALL_PENDING = {
    'results': [
        {'land_internal_record_id': L1, 'status': 'pending', 'land_fields': {}},
        {'land_internal_record_id': L2, 'status': 'pending', 'land_fields': {}},
    ],
    'farmer_fields': None,
}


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
    return land_lookup.enrich_lands(value, source, message, env=env, transport=stub.transport())


class RequestTests(unittest.TestCase):
    def test_one_call_with_every_land_that_has_a_land_id(self):
        stub = Stub(body=ALL_PENDING)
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
        stub = Stub(body=ALL_PENDING)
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
        stub = Stub(body=ALL_PENDING)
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

    def test_no_blocking_call_on_a_running_event_loop(self):
        stub = Stub(body=FOUND_TWO)

        async def on_loop():
            return run(stub)

        with self.assertLogs('oan-land-lookup', logging.ERROR):
            out = asyncio.run(on_loop())
        self.assertEqual(out, sections())
        self.assertEqual(stub.requests, [])

    def test_enabled_without_url_or_key_logs_and_changes_nothing(self):
        stub = Stub(body={})
        with self.assertLogs('oan-land-lookup', logging.ERROR):
            out = run(stub, env={'OAN_LAND_LOOKUP_ENABLED': 'true'})
        self.assertEqual(out, sections())
        self.assertEqual(stub.requests, [])


class ResponseTests(unittest.TestCase):
    def test_found_land_takes_nrlais_fields_and_the_farmer_takes_its_centre(self):
        out = run(Stub(body=FOUND_TWO))
        first, second = out['farmer_lands']
        for key, value in FOUND_FIELDS.items():
            self.assertEqual(first[key], value)
        self.assertEqual(first['shape_coordinates_json']['type'], 'Polygon')
        self.assertEqual(first['land_ownership_type'], 'OWNER')
        self.assertEqual(second, sections()['farmer_lands'][1])
        location = out['farmer_location'][0]
        self.assertEqual((location['latitude'], location['longitude'], location['is_orphan']),
                         (8.5, 39.1, True))
        self.assertEqual(location['geo_code_hierarchy_json'], WOREDA)

    def test_multipolygon_keeps_every_part(self):
        multi = {
            'type': 'MultiPolygon',
            'coordinates': [
                [[[38.7, 9.0], [38.701, 9.0], [38.701, 9.001], [38.7, 9.0]]],
                [[[38.8, 9.1], [38.8001, 9.1], [38.8001, 9.1001], [38.8, 9.1]]],
            ],
        }
        land_id = 'b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e'
        answer = {
            'results': [{'land_internal_record_id': land_id, 'status': 'found',
                         'land_fields': {**FOUND_FIELDS, 'shape_type': 'MULTIPOLYGON',
                                         'shape_coordinates_json': multi}}],
            'farmer_fields': {'is_orphan': True},
        }
        value = sections()
        value['farmer_lands'] = [{'internal_record_id': land_id, 'land_id': 'AM-ADJ-2231-0098'}]
        out = run(Stub(body=answer), value, source='PULA')
        shape = out['farmer_lands'][0]['shape_coordinates_json']
        self.assertEqual(shape['type'], 'MultiPolygon')
        self.assertEqual(len(shape['coordinates']), 2)
        self.assertEqual(out['farmer_lands'][0]['shape_type'], 'MULTIPOLYGON')

    def test_not_found_sets_only_the_status(self):
        land_id = 'c4e5f6a7-b8c9-4d0e-8f1a-2b3c4d5e6f70'
        answer = {
            'results': [{'land_internal_record_id': land_id, 'status': 'not_found',
                         'land_fields': {'nrlais_status': 'invalid',
                                         'nrlais_checked_at': '2026-12-02T08:30:12Z'}}],
            'farmer_fields': None,
        }
        value = sections()
        value['farmer_lands'] = [{'internal_record_id': land_id, 'land_id': 'OR/99/99/9999',
                                  'land_size': 0.5, 'unit': 'HECTARE'}]
        out = run(Stub(body=answer), value)
        land = out['farmer_lands'][0]
        self.assertEqual(land['nrlais_status'], 'invalid')
        self.assertEqual((land['land_size'], land['unit']), (0.5, 'HECTARE'))
        self.assertEqual(out['farmer_location'], sections()['farmer_location'])

    def test_partial_land_keeps_the_enumerators_area(self):
        answer = {
            'results': [
                {'land_internal_record_id': L1, 'status': 'found',
                 'land_fields': {'shape_type': 'POLYGON', 'shape_coordinates_json': POLYGON,
                                 'nrlais_status': 'valid', 'nrlais_checked_at': '2026-12-02T08:33:40Z'}},
                {'land_internal_record_id': L2, 'status': 'found', 'land_fields': FOUND_FIELDS},
            ],
            'farmer_fields': {'is_orphan': True},
        }
        out = run(Stub(body=answer), sections(first='OR/07/06/0003', second='OR/07/06/0001'))
        first, second = out['farmer_lands']
        self.assertEqual((first['land_size'], first['unit']), (0.5, 'HECTARE'))
        self.assertIn('shape_coordinates_json', first)
        self.assertEqual((second['land_size'], second['unit']), ('1250', 'SQUARE_METER'))

    def test_results_are_matched_by_id_not_position(self):
        answer = copy.deepcopy(FOUND_TWO)
        answer['results'].reverse()
        out = run(Stub(body=answer))
        self.assertEqual(out['farmer_lands'][0]['shape_type'], 'POLYGON')
        self.assertNotIn('shape_type', out['farmer_lands'][1])

    def test_keys_outside_the_contract_are_never_merged(self):
        answer = copy.deepcopy(FOUND_TWO)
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
        out = run(Stub(body=FOUND_TWO), value)
        self.assertEqual(out['farmer_location'], [{'is_orphan': True}])

    def test_all_pending_changes_nothing(self):
        out = run(Stub(body=ALL_PENDING))
        self.assertEqual(out, sections())


class FailureTests(unittest.TestCase):
    def assert_unchanged(self, stub, level=logging.WARNING):
        with self.assertLogs('oan-land-lookup', level):
            out = run(stub)
        self.assertEqual(out, sections())
        self.assertEqual(len(stub.requests), 1)

    def test_bad_request_and_wrong_key_are_errors(self):
        self.assert_unchanged(Stub(400, {'error': 'invalid_request', 'detail': 'lands[0].land_id'}),
                              logging.ERROR)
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
            out = run(stub)
            self.assertEqual([land['land_id'] for land in out['farmer_lands']],
                             ['OR/07/06/0001', 'OR/07/06/0002'])


class MessageIdTests(unittest.TestCase):
    def test_message_id_from_the_envelope(self):
        self.assertEqual(land_lookup.message_id_of({'ingest_message_id': 'a'}), 'a')
        self.assertEqual(land_lookup.message_id_of({'message_id': 'b'}), 'b')
        self.assertEqual(land_lookup.message_id_of({'header': {'message_id': 'c'}}), 'c')
        self.assertIsNone(land_lookup.message_id_of({'payload': {}}))
        self.assertIsNone(land_lookup.message_id_of(None))


class EnricherWiringTests(unittest.TestCase):
    def test_odk_and_dci_enrichers_call_it_after_building_sections(self):
        src = ROOT / 'src/openg2p_registry_farmer_extension'
        odk = (src / 'odk/enricher.py').read_text(encoding='utf-8')
        dci = (src / 'ingestion_pipeline/enricher_services/g2p_farmer_enricher_services.py').read_text(encoding='utf-8')
        self.assertLess(odk.index('intake_sections(raw)'),
                        odk.index('enrich_lands(raw["oan_intake_sections"], "ODK"'))
        self.assertLess(dci.index('prepare_sections(deepcopy(data), household_of)'),
                        dci.index('enrich_lands(sections, source'))
        self.assertLess(dci.index('enrich_lands(sections, source'), dci.index('store_documents(sections'))


if __name__ == '__main__':
    unittest.main()
