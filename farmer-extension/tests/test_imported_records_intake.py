"""The ATI Imported Records connector: the Pula intake contract, with import_source "Imported Records" and no id of its own (docs/imported-records-intake.md)."""
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from openg2p_registry_farmer_extension.ingestion_pipeline import (
    IMPORTED_RECORDS_ACTOR,
    IMPORTED_RECORDS_DATA_MODEL,
    SIGNED_DATA_MODELS,
)
from openg2p_registry_farmer_extension.ingestion_pipeline.actor import collector
from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
from openg2p_registry_farmer_extension.register_domain.fields import OAN_FIELDS

PACKAGE = Path(__file__).resolve().parents[1] / 'src/openg2p_registry_farmer_extension'


def message(**identity):
    return {'sections': {
        'farmer_household_lookup': [{'is_household_head': True}],
        'farmer_identity': [{'import_source': 'Imported Records', 'import_sources': ['ati_db'], **identity}],
        'farmer_personal_details': [{'first_name': 'ABEBE', 'middle_name': 'KEBEDE'}],
        'farmer_lands': [{'land_ref': 'land-1', 'land_id': 'P-1', 'land_ownership_type': 'owner',
                          'land_size': 1.5, 'unit': 'HECTARE'}],
    }}


def no_household(household, source):
    raise AssertionError('not expected')


def test_imported_records_is_a_signed_connector_without_an_id_of_its_own():
    assert IMPORTED_RECORDS_DATA_MODEL in SIGNED_DATA_MODELS
    connector = sections.CONNECTORS['IMPORTED RECORDS']
    assert (connector.actor, connector.farmer_id, connector.data_model) == (
        IMPORTED_RECORDS_ACTOR, None, IMPORTED_RECORDS_DATA_MODEL)
    # No field of its own on the intake or the register.
    assert not any('imported' in field for fields in OAN_FIELDS.values() for field in fields)


def test_an_imported_records_message_becomes_intake_sections():
    prepared, source = sections.prepare_sections(message(), no_household)
    assert source == 'IMPORTED RECORDS'
    identity = prepared['farmer_identity'][0]
    assert identity['import_source'] == 'Imported Records'
    assert identity['import_sources'] == ['ati_db']
    land = prepared['farmer_lands'][0]
    assert 'land_ref' not in land and land['internal_record_id']


def test_pula_still_needs_its_farmer_id():
    pula = message(import_source='PULA')
    with pytest.raises(ValueError, match='pula_id is required'):
        sections.prepare_sections(pula, no_household)


def test_imported_records_creator_ignores_the_payload_actor():
    classified = SimpleNamespace(data_model_id=IMPORTED_RECORDS_DATA_MODEL)
    for data in ({'actor': 'Ministry Admin'}, {}, None):
        assert collector(classified, SimpleNamespace(enriched_data_json=data)) == IMPORTED_RECORDS_ACTOR


def test_the_seed_routes_imported_records_messages_to_the_farmer_registration_intake():
    rules = PACKAGE / 'meta_data/registry-inbound-message-rules'
    seeded = '\n'.join(line for path in (PACKAGE / 'meta_data/data-models/data_models.sql', *rules.glob('*.sql'),
                                         PACKAGE / 'meta_data/register-metadata/g2p_registry_documents.sql')
                       for line in path.read_text(encoding='utf-8').splitlines() if 'imported_records_to_farmer_intake' in line)
    assert "'IMPORTED_RECORDS_TO_FARMER_INTAKE','$.body.header.sender_id=>^ati-imported-records-partner$'" in seeded
    assert "'$.body.signature','$.body.message'" in seeded
    # The Farmer register and its "Farmer registration" intake form, through the farmer create enricher.
    assert re.search(r"'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,"
                     r"'[^']*','\$\.body\.message\.search_response\[0\]\.data\.reg_records\[0\]',"
                     r"'G2PDciFarmerCreateEnricherService'", seeded)
    assert "'imported_records_to_farmer_intake.j2','templates'" in seeded
    template = (PACKAGE / 'templates/imported_records_to_farmer_intake.j2').read_text(encoding='utf-8')
    assert '{{ expanded.oan_intake_sections | tojson }}' in template
