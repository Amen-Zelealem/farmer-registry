"""The direct NRLAIS call in land_data_enrichment.enrich_land, and its fallback to POST /v1/lookups."""
import json
import logging
import unittest
from unittest import mock

import httpx
from openg2p_registry_farmer_extension.external_integrations.nrlais import client as nrlais_client, land_data_enrichment as enrichment
from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import MAX_TEXT, parse_change

try:
    import pyproj  # noqa: F401
    import shapely  # noqa: F401
    GEOMETRY = True
except ImportError:
    GEOMETRY = False

ENV = {'OAN_LAND_LOOKUP_ENABLED': 'true', 'OAN_NRLAIS_BASE_URL': 'http://nrlais.test/pub-api/v1/',
       'OAN_NRLAIS_API_KEY': 'nrlais-key', 'OAN_LAND_LOOKUP_URL': 'http://land.test',
       'OAN_LAND_LOOKUP_API_KEY': 'land-key'}
SQUARE = 'POLYGON((37.7 6.2, 37.8 6.2, 37.8 6.3, 37.7 6.3, 37.7 6.2))'


def parcel(**fields):
    return {'parcelArea': 18250.50, 'landUse': 'Annual Crop',
            'rights': [{'party': {'isOrphan': 'Yes'}}], **fields}


def sections(*land_ids):
    return {'farmer_lands': [{'internal_record_id': f'id-{land_id}', 'land_id': land_id,
                              'land_size': 0.5, 'unit': 'HECTARE'} for land_id in land_ids]}


class Nrlais:
    """Stands in for both services. `answers` maps (identifier, land id) to an
    answer: a parcel, an HTTP status or an exception. Anything else is a 404."""

    def __init__(self, answers=None, lookups=None):
        self.answers, self.lookups = answers or {}, lookups or {'results': []}
        self.asked, self.posted, self.requests = [], [], []

    def __call__(self, request):
        self.requests.append(request)
        if request.url.host == 'land.test':
            self.posted.append(json.loads(request.content))
            return httpx.Response(200, json=self.lookups)
        asked = next((name, request.url.params[name]) for name in nrlais_client.IDENTIFIERS
                     if name in request.url.params)
        self.asked.append(asked)
        answer = self.answers.get(asked, 404)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={'error': 'x'})
        return httpx.Response(200, json=answer if 'raw' in answer else {'parcel': answer})


class DirectTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(nrlais_client, 'MIN_INTERVAL_SECONDS', 0)
        patch.start()
        self.addCleanup(patch.stop)
        nrlais_client._next_request_at = 0.0

    def run_lookup(self, stub, value, env=ENV):
        return enrichment.enrich_land(value, 'ODK', 'm-1', env=env, transport=httpx.MockTransport(stub))

    def test_found_land_is_updated_without_the_land_service(self):
        stub = Nrlais({('upid', 'A'): parcel()})
        out = self.run_lookup(stub, sections('A'))
        land = out['farmer_lands'][0]
        self.assertEqual((land['land_size'], land['unit'], land['current_land_use'], land['nrlais_status']),
                         ('18250.5', 'SQUARE_METER', 'Annual Crop', 'valid'))
        self.assertTrue(land['nrlais_checked_at'].endswith('Z'))
        self.assertEqual(out['farmer_location'], [{'is_orphan': True}])
        self.assertEqual(stub.posted, [])
        request = stub.requests[0]
        self.assertEqual(request.url.path, '/pub-api/v1/parcel-data')
        self.assertEqual(request.headers['api-key'], 'nrlais-key')
        self.assertEqual(dict(request.url.params), {'upid': 'A', 'data-depth': '3'})

    def test_adjudication_id_is_tried_after_the_upid(self):
        stub = Nrlais({('adjudication-id', 'A'): parcel()})
        out = self.run_lookup(stub, sections('A'))
        self.assertEqual(stub.asked, [('upid', 'A'), ('adjudication-id', 'A')])
        self.assertEqual(out['farmer_lands'][0]['nrlais_status'], 'valid')

    def test_not_found_or_ambiguous_is_an_answer(self):
        for status in (404, 400):
            stub = Nrlais({('adjudication-id', 'A'): status})
            land = self.run_lookup(stub, sections('A'))['farmer_lands'][0]
            self.assertEqual(land['nrlais_status'], 'invalid')
            self.assertEqual((land['land_size'], land['unit']), (0.5, 'HECTARE'))
            self.assertEqual(stub.posted, [])

    def test_every_failure_goes_to_the_land_service(self):
        for failure in (401, 403, 429, 500, 503, httpx.ConnectTimeout('slow'), httpx.ConnectError('refused'),
                        {'raw': 1, 'parcel': 'text'}):
            stub = Nrlais({('upid', 'A'): failure},
                          {'results': [{'land_internal_record_id': 'id-A', 'status': 'found',
                                        'land_fields': {'land_size': '7', 'nrlais_status': 'valid'}}]})
            with self.assertLogs('oan-land-lookup', logging.WARNING):
                out = self.run_lookup(stub, sections('A'))
            self.assertEqual(stub.asked, [('upid', 'A')], failure)
            self.assertEqual(stub.posted[0]['lands'], [{'land_internal_record_id': 'id-A', 'land_id': 'A'}])
            self.assertEqual(out['farmer_lands'][0]['land_size'], '7')

    def test_only_unanswered_lands_go_to_the_land_service(self):
        stub = Nrlais({('upid', 'A'): parcel(), ('upid', 'B'): 503, ('upid', 'C'): parcel()})
        with self.assertLogs('oan-land-lookup', logging.WARNING):
            out = self.run_lookup(stub, sections('A', 'B', 'C'))
        self.assertEqual([land['land_id'] for land in stub.posted[0]['lands']], ['B', 'C'])
        self.assertEqual(stub.asked, [('upid', 'A'), ('upid', 'B')])
        self.assertEqual(out['farmer_lands'][0]['nrlais_status'], 'valid')
        self.assertNotIn('nrlais_status', out['farmer_lands'][1])

    def test_lands_sharing_an_id_are_asked_once(self):
        value = sections('A', 'A')
        value['farmer_lands'][1]['internal_record_id'] = 'other'
        stub = Nrlais({('upid', 'A'): parcel()})
        out = self.run_lookup(stub, value)
        self.assertEqual(len(stub.asked), 1)
        self.assertEqual([land['nrlais_status'] for land in out['farmer_lands']], ['valid', 'valid'])

    def test_both_services_down_leaves_the_intake_as_entered(self):
        stub = Nrlais({('upid', 'A'): 503})
        with self.assertLogs('oan-land-lookup', logging.WARNING):
            out = self.run_lookup(stub, sections('A'), {k: v for k, v in ENV.items() if 'LOOKUP_URL' not in k})
        self.assertEqual(out, sections('A'))

    def test_without_nrlais_settings_only_the_land_service_is_called(self):
        for missing in ('OAN_NRLAIS_BASE_URL', 'OAN_NRLAIS_API_KEY'):
            stub = Nrlais({('upid', 'A'): parcel()})
            self.run_lookup(stub, sections('A'), {k: v for k, v in ENV.items() if k != missing})
            self.assertEqual((stub.asked, len(stub.posted)), ([], 1))

    def test_missing_values_never_blank_the_form(self):
        stub = Nrlais({('upid', 'A'): {'parcelArea': 0, 'landUse': '  ', 'geometryWkt': None}})
        land = self.run_lookup(stub, sections('A'))['farmer_lands'][0]
        self.assertEqual((land['land_size'], land['unit'], land['nrlais_status']), (0.5, 'HECTARE', 'valid'))
        self.assertNotIn('current_land_use', land)

    def test_land_use_keeps_nrlais_own_wording(self):
        long_name = 'Rain fed annual crops ' + 'x' * 200
        for given, kept in (('Rain fed annual crops', 'Rain fed annual crops'), ('  Built   up area ', 'Built up area'),
                            ('Wetland', 'Wetland'), (long_name, long_name[:MAX_TEXT])):
            fields = nrlais_client.land_fields({'landUse': given}, 'A')
            self.assertEqual(fields['current_land_use'], kept)
            parse_change({'farmer_internal_record_id': 'F', 'section_id': 'farmer_lands',
                          'rows': [{'internal_record_id': 'L', **fields}]})  # what is looked up can be saved

    def test_land_use_leaves_out_nrlais_words_for_no_value(self):
        for placeholder in ('Undefined', 'None', ' n/a ', '', None):
            self.assertNotIn('current_land_use', nrlais_client.land_fields({'landUse': placeholder}, 'A'))

    def test_requests_are_spaced_out_and_the_budget_ends_the_run(self):
        with mock.patch.object(nrlais_client, 'MIN_INTERVAL_SECONDS', 60), \
                mock.patch.object(nrlais_client.time, 'sleep') as sleep, \
                self.assertLogs('oan-land-lookup', logging.WARNING):
            stub = Nrlais({('upid', 'A'): parcel(), ('upid', 'B'): parcel()})
            self.run_lookup(stub, sections('A', 'B'))
        self.assertEqual(stub.asked, [('upid', 'A')])  # B's turn comes after the 8 s budget
        self.assertEqual([land['land_id'] for land in stub.posted[0]['lands']], ['B'])
        sleep.assert_called_once()  # before the land service calls the same NRLAIS

    @unittest.skipUnless(GEOMETRY, 'needs shapely and pyproj')
    def test_geometry_in_degrees_and_in_utm_metres(self):
        utm = 'MULTIPOLYGON(((361700 685500, 361800 685500, 361800 685600, 361700 685600, 361700 685500)))'
        stub = Nrlais({('upid', 'A'): parcel(geometryWkt=SQUARE), ('upid', 'B'): parcel(geometryWkt=utm)})
        first, second = self.run_lookup(stub, sections('A', 'B'))['farmer_lands']
        self.assertEqual(first['shape_type'], 'POLYGON')
        self.assertEqual(first['shape_coordinates_json']['coordinates'][0][0], [37.7, 6.2])
        self.assertEqual(second['shape_type'], 'MULTIPOLYGON')
        longitude, latitude = second['shape_coordinates_json']['coordinates'][0][0][0]
        self.assertAlmostEqual(longitude, 37.75, places=1)
        self.assertAlmostEqual(latitude, 6.2, places=1)
        json.dumps(second)

    @unittest.skipUnless(GEOMETRY, 'needs shapely and pyproj')
    def test_unusable_geometry_keeps_the_other_values(self):
        stub = Nrlais({('upid', 'A'): parcel(geometryWkt='POINT(37 6)')})
        with self.assertLogs('oan-land-lookup', logging.WARNING):
            land = self.run_lookup(stub, sections('A'))['farmer_lands'][0]
        self.assertEqual((land['nrlais_status'], land['land_size']), ('valid', '18250.5'))
        self.assertNotIn('shape_type', land)


if __name__ == '__main__':
    unittest.main()
