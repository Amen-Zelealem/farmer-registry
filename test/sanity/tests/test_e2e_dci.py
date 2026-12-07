import pytest

from sanity import fixtures
from sanity import dci as _dci
from sanity.dci import build_search_envelope

# End-to-end DCI search through the full PEP path:
#   partner signs the DCI envelope + an embedded consent JWS with its PM key ->
#   registry verifies the envelope (PM key) -> registry calls Consent Manager
#   /validate for the consent JWS -> registry renders each record through the
#   register's outgoing DCI template -> registry clamps the rendered record to
#   the consented scopes.
#
# The record searched for is the sanity farmer injected by the data-seed Job, so
# these assertions never depend on `dbSeed.loadSampleData` being on.
#
# Farmer field-specific test (Set 2): the farmer DCI template
# (openg2p_farmer_to_dci) nests the demographics under
# <scope>.demographic_info, so the assertion below reaches one level deeper than
# the reference registry's individual_to_dci template does.

SEARCH_PATH = "/dci/registry/sync/search"


def _post_search(partner_client, envelope):
    """POST a DCI search. DCI answers HTTP 200 even for a rejection.

    Prefers the harness helper, which retries ONLY a transient dependency 5xx
    (e.g. Consent Manager handing out a stale pooled DB connection); a genuine
    policy denial is returned immediately and still fails the assertion.

    A variant image is built FROM a PINNED base image, so this overlay can be
    newer than the harness it lands on. Falling back to a plain POST keeps the
    suite runnable on a base image that predates the helper, instead of dying at
    collection with ImportError.
    """
    post = getattr(_dci, "post_search", None)
    if post is not None:
        return post(partner_client, SEARCH_PATH, envelope)
    r = partner_client.post(SEARCH_PATH, json=envelope)
    assert r.status_code == 200, r.text
    return r.json()


def _meta(resp):
    return (resp.get("header") or {}).get("meta") or {}


def _records(resp):
    search_response = (resp.get("message") or {}).get("search_response") or []
    if not search_response:
        return []
    return (search_response[0].get("data") or {}).get("reg_records") or []


def _require_succ(resp):
    header = resp.get("header") or {}
    status = header.get("status")
    reason = header.get("status_reason_message") or ""
    if status == "rjct" and "pending" in reason.lower():
        pytest.skip(f"consent policy pending approval (AWE enabled): {reason}")
    assert status == "succ", f"expected 'succ', got '{status}': {reason}"
    return resp


@pytest.mark.e2e
def test_dci_search_returns_the_consented_record(partner_client, cfg, priv, seeded, farmer_seeded, step):
    """The happy path: the partner actually gets the data it consented to."""
    step(f"building signed DCI search envelope (reg_type={cfg.reg_type}, search_text={cfg.search_text!r})")
    step(f"attaching consent object for scopes={cfg.data_scopes} (signed as a JWS with the PM partner key)")
    envelope = build_search_envelope(cfg, priv, with_consent=True)
    step(f"sending DCI search to partner-api {SEARCH_PATH} — registry will verify the envelope (PM key), "
         "call Consent Manager /validate, render each record through the DCI template, and clamp to consented scopes")
    resp = _require_succ(_post_search(partner_client, envelope))
    step("received DCI response with status='succ'")

    records = _records(resp)
    step(f"response carried {len(records)} record(s)")
    assert records, (
        f"no records returned for search_text '{cfg.search_text}'. The sanity farmer "
        f"{fixtures.FARMER_FUNCTIONAL_ID} should match. If the register is otherwise "
        f"healthy, check that dbSeed.loadTemplates=true — without the DCI template in "
        f"MinIO every record fails to render and the error surfaces as an empty 200."
    )

    # Consent asked for the farmer_personal_details scope, so it must be present
    # AND carry the values the data-seed Job injected. The farmer DCI template
    # nests name/birth_date under a `demographic_info` block inside the scope.
    scope = cfg.data_scopes[0]
    record = records[0]
    assert scope in record, f"consented scope '{scope}' missing from record: {sorted(record)}"

    step(f"asserting consented scope '{scope}' is present and carries the seeded demographics")
    demographic = (record.get(scope) or {}).get("demographic_info") or {}
    name = demographic.get("name") or {}
    assert name.get("given_name") == fixtures.FARMER["first_name"]
    assert name.get("surname") == fixtures.FARMER["last_name"]
    assert demographic.get("birth_date") == fixtures.FARMER["birth_date"]
    step("consented record returned the correct given_name / surname / birth_date ✓")


@pytest.mark.e2e
def test_dci_search_clamps_to_consented_scopes(partner_client, cfg, priv, seeded, farmer_seeded):
    """Fields outside the consented scopes must not come back.

    Clamping is a strict allow-list over the rendered record's TOP-LEVEL keys,
    so this asserts both directions: the consented scope survives, and every
    scope we did not consent to is absent.
    """
    resp = _require_succ(
        _post_search(partner_client, build_search_envelope(cfg, priv, with_consent=True))
    )
    if _meta(resp).get("consent_enforcement") != "enabled":
        pytest.skip("consent enforcement disabled — nothing is clamped")

    records = _records(resp)
    assert records, "no records to assert clamping on"

    allowed = set(cfg.data_scopes)
    for record in records:
        leaked = set(record.keys()) - allowed
        assert not leaked, f"record leaked fields outside consented scopes: {sorted(leaked)}"
        for denied in cfg.denied_scopes:
            assert denied not in record, f"unconsented scope '{denied}' was returned"


# ── Finding a farmer by any ID it has (FARMER_ID / FID, UIN, RID) ─────────────────
#
# Partners (Crop Sown, Livestock, and systems outside OpenG2P) find a farmer by
# whichever ID they hold. The Farmer ID is the one every farmer has; the Fayda ID
# (UIN) and the Fayda registration ID (RID) are optional. The partner API maps the
# DCI id types to columns by configuration (helm values
# REGISTRY_PARTNER_API_DCI_ID_TYPE_COLUMNS); a type missing there is answered
# "Identifier type ... is not searchable", which fails these tests on purpose.
#
# The rendered record lists each ID the farmer has under the same type it can be
# searched by (UIN first when there is one), and never labels the Farmer ID UIN.
# Clamping keeps whole top-level blocks, so the farmer_personal_details block,
# when consented, carries that list.


def _id_search(cfg, priv, query_type, query):
    """The harness's signed, consented envelope, its query swapped for `query`, signed again."""
    from sanity.signing import alg_for_key, sign_dci_envelope

    envelope = build_search_envelope(cfg, priv, with_consent=True)
    criteria = envelope["message"]["search_request"][0]["search_criteria"]
    criteria["query_type"] = query_type
    criteria["query"] = query
    envelope["signature"] = sign_dci_envelope(envelope["header"], envelope["message"], priv, cfg.pm_kid,
                                              alg=alg_for_key(priv))
    return envelope


def _by_id(cfg, priv, id_type, value):
    return _id_search(cfg, priv, "idtype-value", {"type": id_type, "value": value})


def _person(record):
    return record.get("farmer_personal_details") or {}


def _ids(record):
    """[(type, value)] of the record's farmer, or None when its block was not consented."""
    person = _person(record)
    if not person:
        return None
    return [(i.get("identifier_type"), i.get("identifier_value")) for i in person.get("member_identifier") or []]


def _surname(record):
    return ((_person(record).get("demographic_info") or {}).get("name") or {}).get("surname")


def _only_record(resp, what):
    records = _records(_require_succ(resp))
    assert len(records) == 1, f"{what}: expected exactly one farmer, got {len(records)}"
    return records[0]


NO_FAYDA_IDS = [("FARMER_ID", fixtures.NO_FAYDA_FUNCTIONAL_ID), ("RID", fixtures.NO_FAYDA_RID)]


@pytest.mark.e2e
@pytest.mark.parametrize("id_type", ["FARMER_ID", "FID"])
def test_a_farmer_without_a_fayda_id_is_found_by_farmer_id(partner_client, cfg, priv, seeded, farmer_seeded,
                                                          step, id_type):
    step(f"searching by {id_type}={fixtures.NO_FAYDA_FUNCTIONAL_ID} (a farmer with no Fayda ID)")
    record = _only_record(_post_search(partner_client, _by_id(cfg, priv, id_type, fixtures.NO_FAYDA_FUNCTIONAL_ID)),
                          f"{id_type} search")
    ids = _ids(record)
    if ids is None:
        pytest.skip("farmer_personal_details not consented (SANITY_DATA_SCOPES): the farmer was found, "
                    "its IDs are not visible")
    assert _surname(record) == fixtures.NO_FAYDA_FARMER["last_name"]
    assert ids == NO_FAYDA_IDS, f"expected the Farmer ID and RID only, never a UIN: {ids}"
    step("found by Farmer ID; IDs listed as FARMER_ID and RID, no UIN ✓")


@pytest.mark.e2e
def test_a_farmer_without_a_fayda_id_is_found_by_rid(partner_client, cfg, priv, seeded, farmer_seeded, step):
    step(f"searching by RID={fixtures.NO_FAYDA_RID}")
    record = _only_record(_post_search(partner_client, _by_id(cfg, priv, "RID", fixtures.NO_FAYDA_RID)), "RID search")
    if _ids(record) is not None:
        assert _surname(record) == fixtures.NO_FAYDA_FARMER["last_name"]
        assert _ids(record) == NO_FAYDA_IDS
    step("found by RID ✓")


@pytest.mark.e2e
def test_a_farmer_with_a_fayda_id_is_found_by_it_and_lists_it_first(partner_client, cfg, priv, seeded,
                                                                   farmer_seeded, step):
    step(f"searching by UIN={fixtures.FARMER_FOUNDATIONAL_ID}")
    record = _only_record(_post_search(partner_client, _by_id(cfg, priv, "UIN", fixtures.FARMER_FOUNDATIONAL_ID)),
                          "UIN search")
    ids = _ids(record)
    if ids is None:
        pytest.skip("farmer_personal_details not consented (SANITY_DATA_SCOPES)")
    assert _surname(record) == fixtures.FARMER["last_name"]
    assert ids == [("UIN", fixtures.FARMER_FOUNDATIONAL_ID), ("FARMER_ID", fixtures.FARMER_FUNCTIONAL_ID)]
    step("found by Fayda ID; UIN listed first, then FARMER_ID ✓")


@pytest.mark.e2e
def test_one_search_finds_farmers_by_any_of_several_ids(partner_client, cfg, priv, seeded, farmer_seeded, step):
    """A partner holding different IDs for different farmers asks once, with $or."""
    query = {"type": "expression", "value": {"expression": {"query": {"$or": [
        {"foundational_id": {"$eq": fixtures.FARMER_FOUNDATIONAL_ID}},
        {"functional_record_id": {"$eq": fixtures.NO_FAYDA_FUNCTIONAL_ID}},
    ]}}}}
    step("searching foundational_id = the first farmer's Fayda ID OR functional_record_id = the second's Farmer ID")
    records = _records(_require_succ(_post_search(partner_client, _id_search(cfg, priv, "expression", query))))
    assert len(records) == 2, f"expected both sanity farmers, got {len(records)}"
    surnames = {_surname(record) for record in records}
    if surnames != {None}:
        assert surnames == {fixtures.FARMER["last_name"], fixtures.NO_FAYDA_FARMER["last_name"]}
    step("one $or search returned both farmers ✓")


@pytest.mark.e2e
def test_an_id_nobody_holds_finds_no_farmer(partner_client, cfg, priv, seeded, farmer_seeded):
    resp = _require_succ(_post_search(partner_client, _by_id(cfg, priv, "FARMER_ID", "SANITY-NO-SUCH-FARMER")))
    assert _records(resp) == []
