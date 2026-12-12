"""A Pula intake's creator is fixed; the signed payload cannot name it."""
from types import SimpleNamespace

from openg2p_registry_farmer_extension.ingestion_pipeline import PULA_ACTOR, PULA_DATA_MODEL
from openg2p_registry_farmer_extension.ingestion_pipeline.actor import collector


def test_pula_creator_ignores_the_payload_actor():
    classified = SimpleNamespace(data_model_id=PULA_DATA_MODEL)
    for data in ({"actor": "Ministry Admin"}, {"actor": ""}, {}, None, "x"):
        assert collector(classified, SimpleNamespace(enriched_data_json=data)) == PULA_ACTOR
