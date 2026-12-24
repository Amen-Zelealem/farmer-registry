"""The Gen 1 form's location answers are the Master Data unit ids (the ETH-OAN
pack keeps Gen 1's codes), so they are taken as sent. The *_code fields the
form also sends translate them to the earlier geography."""

import json

from openg2p_registry_farmer_extension.odk.transform import location


def _ids(locale):
    record = location(locale, None)
    units = json.loads(record.get("geo_code_hierarchy_json", '{"hierarchy": []}'))["hierarchy"]
    return [unit["level_value_id"] for unit in units]


GEN1 = {"region": "ET14", "zone": "ET1401", "woreda": "140101", "kebele": "140101101001"}
TRANSLATED = {"region_code": "ET14", "zone_code": "ET1401", "woreda_code": "ET140101", "kebele_code": "ET14010101"}


def test_the_gen1_codes_are_used_over_the_translated_ones():
    assert _ids(GEN1 | TRANSLATED) == ["ET14", "ET1401", "140101", "140101101001"]
    assert location(GEN1 | TRANSLATED, None)["geo_lowest_level_value_id"] == "140101101001"


def test_the_gen1_codes_are_enough_on_their_own():
    assert _ids(GEN1) == ["ET14", "ET1401", "140101", "140101101001"]


def test_an_unlisted_woreda_or_kebele_is_the_other_unit_under_its_parent():
    # openg2p-data ETH-OAN has an "Other" woreda under every zone and an "Other" kebele under every woreda.
    assert _ids(GEN1 | TRANSLATED | {"kebele": "other"}) == ["ET14", "ET1401", "140101", "140101_OTHER_KEBELE"]
    assert _ids(GEN1 | TRANSLATED | {"woreda": "other", "kebele": "other"}) == [
        "ET14", "ET1401", "ET1401_OTHER_WOREDA", "ET1401_OTHER_WOREDA_OTHER_KEBELE"]
    assert location(GEN1 | {"woreda": "other", "kebele": "other"}, None)["geo_lowest_level_value_id"] \
        == "ET1401_OTHER_WOREDA_OTHER_KEBELE"


def test_the_kebele_of_an_other_woreda_is_its_other_kebele():
    assert _ids(GEN1 | {"woreda": "other", "kebele": "140101101001"}) == [
        "ET14", "ET1401", "ET1401_OTHER_WOREDA", "ET1401_OTHER_WOREDA_OTHER_KEBELE"]
    assert _ids(GEN1 | {"woreda": "other", "kebele": ""}) == ["ET14", "ET1401", "ET1401_OTHER_WOREDA"]


def test_an_unlisted_region_or_zone_ends_the_hierarchy():
    # Master Data has no "Other" region or zone.
    assert _ids(GEN1 | {"zone": "other"}) == ["ET14"]
    assert _ids(GEN1 | {"region": "other"}) == []


def test_a_form_that_sends_only_codes_is_unchanged():
    assert _ids(TRANSLATED) == ["ET14", "ET1401", "ET140101", "ET14010101"]
