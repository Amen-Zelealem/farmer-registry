"""The poverty score as the platform's score worker calls it: by keyword, with
the rows of g2p_register_score_contributing_attributes as the configuration."""
import asyncio

from openg2p_registry_farmer_extension.score_compute.services import G2PScoreComputeServicePoverty


def row(name, weight, lookup=None):
    return {"attribute_name": name, "attribute_computation_required": bool(lookup),
            "attribute_computation_value": lookup or {}, "attribute_weightage": weight}


def score(config, values):
    return asyncio.run(G2PScoreComputeServicePoverty().compute_score(
        link_internal_record_id="h1",
        contributing_attribute_config=config,
        contributing_attribute_values=values,
    ))


def test_each_value_is_weighted_by_its_configured_weight():
    config = [row("size_of_group", 0.45), row("number_of_children", 0.55)]
    assert score(config, {"size_of_group": 5, "number_of_children": "3"}) == 3.9


def test_a_missing_or_unreadable_value_adds_nothing():
    config = [row("size_of_group", 0.45), row("number_of_children", 0.55)]
    assert score(config, {"size_of_group": 2, "number_of_children": None}) == 0.9
    assert score(config, {}) == 0.0


def test_a_looked_up_value_uses_the_rows_table():
    config = [row("roof", 2.0, {"thatch": 1.5, "metal": 0})]
    assert score(config, {"roof": "thatch"}) == 3.0
    assert score(config, {"roof": "unlisted"}) == 0.0
