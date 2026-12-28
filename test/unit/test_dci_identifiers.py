"""The IDs in the DCI farmer record: each under the identifier type the partner API searches it by.

UIN is the Fayda ID (the FAN), FARMER_ID the farmer's Farmer ID (OpenG2P's G2P-5719), FID a household member's
own registry ID, RID the Fayda registration ID. The FIN (the fin column) is not listed: partners do not search by it. A farmer without a Fayda ID is sent with FARMER_ID only, never with the Farmer ID labelled UIN, so a receiver outside OpenG2P (A2C,
Grievance, ...) can search the farmer again with any ID it was given. Renders the template the
way the registry does (ChainableUndefined, sorted JSON), without the platform installed.
"""

import json
from pathlib import Path

import pytest
from jinja2 import ChainableUndefined, Environment, Undefined

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension/templates"


def _default(value):
    if isinstance(value, Undefined):
        return None
    raise TypeError(type(value).__name__)


def _render(name, expanded):
    env = Environment(undefined=ChainableUndefined)
    env.policies["json.dumps_kwargs"] = {"sort_keys": True, "default": _default}
    return json.loads(env.from_string((TEMPLATES / name).read_text(encoding="utf-8")).render(expanded=expanded))


def _farmer(**ids):
    member = {"first_name": "Almaz", "functional_record_id": "FR-0000000124", "foundational_id": None}
    household = {"functional_record_id": "HH-000000000001", "household_member": [member]}
    return {"first_name": "Abebe", "internal_record_id": "i-1", "household": household, **ids}


def _types(ids):
    return [(item["identifier_type"], item["identifier_value"]) for item in ids]


def _farmer_lists(record):
    details = record["farmer_personal_details"]
    return [details["member_identifier"], details["demographic_info"]["identifier"]]


@pytest.mark.parametrize("name", ["openg2p_farmer_to_dci.json.j2", "farmer_dci_search_response.j2"])
def test_a_farmer_with_every_id_is_sent_with_each_under_its_own_type(name):
    record = _render(name, _farmer(foundational_id="1234567890123456", functional_record_id="FR-0000000123",
                                   rid="12345678901234567890123456789"))
    for ids in _farmer_lists(record):
        assert _types(ids) == [("UIN", "1234567890123456"), ("FARMER_ID", "FR-0000000123"),
                               ("RID", "12345678901234567890123456789")]
        assert all(item["@type"] == "Identifier" for item in ids)


@pytest.mark.parametrize("name", ["openg2p_farmer_to_dci.json.j2", "farmer_dci_search_response.j2"])
def test_a_farmer_without_a_fayda_id_is_sent_with_the_farmer_id_never_as_uin(name):
    record = _render(name, _farmer(foundational_id=None, functional_record_id="FR-0000000123"))
    for ids in _farmer_lists(record):
        assert _types(ids) == [("FARMER_ID", "FR-0000000123")]


def test_a_blank_fayda_id_counts_as_none_and_a_temp_farmer_id_is_not_sent():
    record = _render("openg2p_farmer_to_dci.json.j2", _farmer(foundational_id="  ", functional_record_id="TEMP-abc"))
    assert all(ids == [] for ids in _farmer_lists(record))


def test_the_first_entry_keeps_the_value_it_always_had():
    # Before, the one entry held the Fayda ID, else the Farmer ID.
    with_fayda = _render("openg2p_farmer_to_dci.json.j2", _farmer(foundational_id="123456789012",
                                                                  functional_record_id="FR-0000000123"))
    without = _render("openg2p_farmer_to_dci.json.j2", _farmer(functional_record_id="FR-0000000123"))
    assert _farmer_lists(with_fayda)[0][0]["identifier_value"] == "123456789012"
    assert _farmer_lists(without)[0][0]["identifier_value"] == "FR-0000000123"


def test_no_id_is_labelled_uin_unless_it_is_a_fayda_id():
    text = json.dumps(_render("openg2p_farmer_to_dci.json.j2", _farmer(functional_record_id="FR-0000000123")))
    assert '"UIN"' not in text
    members = _render("openg2p_farmer_to_dci.json.j2", _farmer(functional_record_id="FR-0000000123"))
    member_lists = [m["member_identifier"] for m in members["family_details"]["member_list"]]
    assert [("FID", "FR-0000000124")] in [_types(ids) for ids in member_lists]  # a member, by its own ID


@pytest.mark.parametrize("name", ["openg2p_farmer_to_dci.json.j2", "farmer_dci_search_response.j2"])
@pytest.mark.parametrize("invalid_id", [
    "FR-000000000001",
    "FR-000000001",
    "TEMP-abc",
    "FR-１２３４５６７８９０",
])
def test_non_canonical_farmer_ids_are_not_sent_as_farmer_id(name, invalid_id):
    record = _render(name, _farmer(foundational_id="1234567890123456", functional_record_id=invalid_id))
    for ids in _farmer_lists(record):
        assert _types(ids) == [("UIN", "1234567890123456")]
    member_lists = [m["member_identifier"] for m in record["family_details"]["member_list"]]
    assert [("FID", "FR-0000000124")] in [_types(ids) for ids in member_lists]
    assert _types(record["family_details"]["group_identifier"]) == [("FID", "HH-000000000001")]


def _partner_api_env():
    import yaml

    values = yaml.safe_load((ROOT / "helm/openg2p-farmer-registry/values.yaml").read_text(encoding="utf-8"))
    env = values["registry"]["partnerApi"]["envVars"]
    return (json.loads(env["REGISTRY_PARTNER_API_DCI_ID_TYPE_COLUMNS"]),
            json.loads(env["REGISTRY_PARTNER_API_DCI_ALLOWED_SEARCH_FIELDS"]))


def test_every_id_type_sent_can_be_searched_by_the_partner_api_on_the_column_it_came_from():
    columns, allowed = _partner_api_env()
    assert {"FID": "functional_record_id", "FARMER_ID": "functional_record_id", "UIN": "foundational_id",
            "RID": "rid"}.items() <= columns.items()
    assert set(columns.values()) <= set(allowed), "a mapped column is not searchable"


def test_the_partner_api_keeps_every_field_the_platform_allows_by_default():
    _, allowed = _partner_api_env()
    assert {"functional_record_id", "first_name", "middle_name", "last_name", "given_name", "gender", "birth_date",
            "foundational_id", "record_name", "record_status", "search_text"} <= set(allowed)


# --- inbound: a DCI farmer record received (templates/dci_to_openg2p_farmer.json.j2) -------------


def _inbound(identifier, member_identifier=None):
    person = {"demographic_info": {"name": {"first_name": "Abebe"}, "identifier": identifier}}
    member = {"demographic_info": {"name": {"first_name": "Almaz"}},
              "member_identifier": member_identifier if member_identifier is not None else []}
    record = {"famer_personal_details": person, "family_details": {"member_list": [member]}}
    env = Environment(undefined=ChainableUndefined)
    text = (TEMPLATES / "dci_to_openg2p_farmer.json.j2").read_text(encoding="utf-8")
    return json.loads(env.from_string(text).render(expanded=record))


def _fayda(rendered):
    return (rendered["farmer_personal_info"][0]["foundational_id"],
            rendered["household_members"][0]["foundational_id"])


def _fin(rendered):
    return (rendered["farmer_personal_info"][0]["fin"], rendered["household_members"][0]["fin"])


def test_a_received_record_takes_the_fayda_id_by_its_type_never_the_farmer_id():
    # What this registry sends now: the Farmer ID next to the Fayda ID, in either order.
    ids = [{"identifier_type": "FARMER_ID", "identifier_value": "FR-0000000123"},
           {"identifier_type": "RID", "identifier_value": "12345678901234567890123456789"},
           {"identifier_type": "UIN", "identifier_value": "1234 5678 9012 3456"}]
    members = [{"identifier_type": "FID", "identifier_value": "FR-0000000124"},
               {"identifier_type": "FIN", "identifier_value": "123456789012"}]
    rendered = _inbound(ids, members)
    # The Fayda ID takes the FAN; the member's FIN is the member's fin.
    assert _fayda(rendered) == ("1234567890123456", "") and _fin(rendered) == ("", "123456789012")


def test_a_received_record_without_a_fayda_id_has_none():
    ids = [{"identifier_type": "FARMER_ID", "identifier_value": "FR-0000000123"}]
    assert _fayda(_inbound(ids, [{"identifier_type": "FID", "identifier_value": "FR-0000000124"}])) == ("", "")


def test_a_sender_that_sends_one_untyped_identifier_still_gives_the_fayda_id():
    # The shape received before: one identifier object, its type not always set.
    rendered = _inbound({"identifier_value": "123456789012"},
                        [{"identifier_type": "NATIONAL_ID", "identifier_value": "1234567890123456"}])
    assert _fayda(rendered) == ("", "1234567890123456") and _fin(rendered) == ("123456789012", "")


def test_a_received_fan_and_fin_go_to_their_own_fields():
    ids = [{"identifier_type": "FIN", "identifier_value": "1234 5678 9012"},
           {"identifier_type": "FAN", "identifier_value": "1234567890123456"}]
    rendered = _inbound(ids)
    assert rendered["farmer_personal_info"][0]["foundational_id"] == "1234567890123456"
    assert rendered["farmer_personal_info"][0]["fin"] == "123456789012"


@pytest.mark.parametrize("name", ["openg2p_farmer_to_dci.json.j2", "farmer_dci_search_response.j2"])
def test_a_farmers_fin_is_not_listed_as_an_identifier(name):
    """Partners do not search by FIN, so it is not offered as an ID to search with."""
    record = _render(name, _farmer(foundational_id="1234567890123456", functional_record_id="FR-0000000123",
                                   fin="123456789012"))
    for ids in _farmer_lists(record):
        assert _types(ids) == [("UIN", "1234567890123456"), ("FARMER_ID", "FR-0000000123")]


def test_partners_do_not_search_the_fin_column():
    """FIN still maps to foundational_id, as on the running releases (the deployment refuses a changed setting),
    so only an older farmer whose Fayda ID is a FIN is found by FIN."""
    columns, allowed = _partner_api_env()
    assert columns["FIN"] == columns["FAN"] == columns["UIN"] == "foundational_id"
    assert "fin" not in allowed and "fin" not in columns.values()
