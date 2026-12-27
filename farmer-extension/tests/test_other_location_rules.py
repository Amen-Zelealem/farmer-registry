"""Woreda (Other) and Kebele (Other) are asked when the location picked is an "Other" unit of the geography,
told apart by its id: the box shows on that level's "Other" (LocationOtherWidget) and the server requires it
when the location saved is one. The ids come from the openg2p-data pack the registry pins (docker/db-seed/Dockerfile),
so each rule's value is checked against that pack's units: a woreda rule that matched a kebele, or nothing,
would leave the name the farmer gives unasked or unchecked. Needs the network to read the pinned pack; skipped without it.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PACK_VALUES = "https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/openg2p-data/{ref}/packs/ETH-OAN/values.json"
WOREDA, KEBELE = "l3", "l4"


def shown_when(widget_id):
    """The text the location id must contain for the box to be asked: the widget's suffix, its require rule's value."""
    widget = next(w for w in definitions.widgets(definitions.section("farmer_location")) if w.get("widget-id") == widget_id)
    (rule,) = [a["condition"] for a in widget["widget-data-options"]["actions"] if a["action"] == "require"]
    assert rule["field"].endswith(".geo_lowest_level_value_id") and rule["operator"] == "contains"
    assert widget["oan-location-other"]["suffix"] == rule["value"]
    return rule["value"]


@pytest.fixture(scope="module")
def units():
    ref = re.search(r"^ARG OPENG2P_DATA_REF=(\w+)$", (ROOT / "docker/db-seed/Dockerfile").read_text(), re.M).group(1)
    try:
        with urllib.request.urlopen(PACK_VALUES.format(ref=ref), timeout=120) as response:
            return json.load(response)
    except OSError as error:
        pytest.skip(f"the pinned openg2p-data pack ({ref}) cannot be read: {error}")


def test_woreda_other_shows_for_the_other_woreda_of_every_zone(units):
    value = shown_when("other_woreda")
    zones = {u["level_value_id"] for u in units if u["level_id"] == "l2"}
    matched = [u for u in units if value in u["level_value_id"]]
    others = {u["parent_level_value_id"] for u in matched if u["level_id"] == WOREDA}
    assert others == zones, "every zone has one \"Other\" woreda the rule finds"
    # The rule also holds for the "Other" kebele of an "Other" woreda, never for a listed woreda's units.
    assert all(u["level_id"] == WOREDA or u["parent_level_value_id"].endswith(value) for u in matched)


def test_kebele_other_shows_for_the_other_kebele_of_every_woreda_and_nothing_else(units):
    value = shown_when("other_kebele")
    woredas = {u["level_value_id"] for u in units if u["level_id"] == WOREDA}
    matched = [u for u in units if value in u["level_value_id"]]
    assert all(u["level_id"] == KEBELE for u in matched)
    assert {u["parent_level_value_id"] for u in matched} == woredas, "every woreda has one \"Other\" kebele"


def test_no_listed_unit_looks_like_an_other_unit(units):
    values = shown_when("other_woreda"), shown_when("other_kebele")
    listed = [u["level_value_id"] for u in units if u.get("pcode_source") != "ETH-OAN"]
    assert not [i for i in listed if any(v in i for v in values)]
