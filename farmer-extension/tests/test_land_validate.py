"""The Lands table's Validate button (nrlais/validate.py): look up, then save on the form or as a
change request, which AWE approves at once."""
import asyncio
import json
import logging
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_farmer_extension.external_integrations.nrlais import (
    client as nrlais_client,
    land_data_enrichment as enrichment,
    validate as land_validate,
)
from openg2p_registry_farmer_extension.external_integrations.nrlais import ingest as nrlais_ingest
from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import parse_change

LAND = land_validate.Land("L1", "F1", "AM/01/0001", "FR-1", None)
FOUND = {"nrlais_status": "valid", "nrlais_checked_at": "2026-12-12T08:00:00Z", "land_size": 18250.5,
         "unit": "SQUARE_METER", "current_land_use": "AGRICULTURAL"}
ENV = {"OAN_LAND_LOOKUP_ENABLED": "true", "OAN_NRLAIS_BASE_URL": "http://nrlais.test/pub-api/v1",
       "OAN_NRLAIS_API_KEY": "k", "OAN_LAND_LOOKUP_URL": "http://land.test", "OAN_LAND_LOOKUP_API_KEY": "k"}


def change(**row):
    return parse_change({"farmer_internal_record_id": "F1", "section_id": "farmer_lands",
                         "rows": [{"internal_record_id": "L1", **(row or FOUND)}]})


# --- the lookup ------------------------------------------------------------------

def answer_with(monkeypatch, nrlais=None, service=None):
    """Both services stubbed: nrlais answers the direct call, service the land service."""
    monkeypatch.setattr(nrlais_client, "MIN_INTERVAL_SECONDS", 0)

    def handler(request):
        if request.url.host == "land.test":
            return httpx.Response(200, json=service or {"results": []})
        status, body = nrlais(request) if nrlais else (503, {})
        return httpx.Response(status, json=body)

    real = enrichment.enrich_land
    monkeypatch.setattr(enrichment, "enrich_land",
                        lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handler)}))


def test_a_parcel_found_directly_gives_its_values(monkeypatch):
    parcel = {"parcelArea": "18250.50", "landUse": "Rain fed annual crops"}
    answer_with(monkeypatch, nrlais=lambda request: (200, {"parcel": parcel}))
    fields = land_validate.look_up(LAND, ENV)
    assert fields["nrlais_status"] == "valid"
    assert fields["land_size"] == 18250.5 and isinstance(fields["land_size"], float)
    assert fields["unit"] == "SQUARE_METER" and fields["current_land_use"] == "Rain fed annual crops"
    change(**fields)  # the Partner API change takes them as they are


def test_no_answer_from_either_service_is_none(monkeypatch, caplog):
    answer_with(monkeypatch)
    with caplog.at_level(logging.WARNING, "oan-land-lookup"):
        assert land_validate.look_up(LAND, ENV) is None


def test_the_land_service_answers_when_nrlais_does_not(monkeypatch):
    service = {"results": [{"land_internal_record_id": "L1", "status": "not_found",
                            "land_fields": {"nrlais_status": "invalid", "nrlais_checked_at": "2026-12-12T08:00:00Z"}}]}
    answer_with(monkeypatch, service=service)
    assert land_validate.look_up(LAND, ENV) == {"nrlais_status": "invalid", "nrlais_checked_at": "2026-12-12T08:00:00Z"}


# --- validate, end to end with the registry stubbed ---------------------------------

class Session:
    def __init__(self, log):
        self.log = log

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        self.log.append("commit")


@pytest.fixture
def registry(monkeypatch):
    """The registry as validate() sees it; `state` sets what each part answers."""
    state = SimpleNamespace(fields=FOUND, form=None, error=None, log=[])

    async def find_land(session, land_record_id):
        return LAND

    async def save_on_form(change, session):
        if state.error:
            raise state.error
        state.log.append(("saved_on_form", change.rows[0]["nrlais_status"]) if state.form else "register")
        return state.form

    async def create_change_request(change, session, **kwargs):
        state.log.append(("change_request", kwargs, change.rows[0]))
        return "CR1"

    import openg2p_fastapi_common.context as context

    monkeypatch.setattr(context, "get_async_session_maker", lambda: (lambda: Session(state.log)))
    monkeypatch.setattr(land_validate, "find_land", find_land)
    monkeypatch.setattr(land_validate, "look_up", lambda land, env: state.fields)
    monkeypatch.setattr(nrlais_ingest.NrlaisIngestService, "_save_on_form", staticmethod(save_on_form))
    monkeypatch.setattr(nrlais_ingest.NrlaisIngestService, "_create_change_request",
                        staticmethod(create_change_request))
    return state


def run(**kwargs):
    return asyncio.run(land_validate.validate("L1", staff_name="Abebe", bearer_token="staff-token",
                                              requester_sub="sub-1", env={"OAN_LAND_LOOKUP_ENABLED": "true",
                                                                          **kwargs}))


def test_a_land_of_the_register_becomes_an_auto_approved_change_request(registry):
    result = run()
    assert (result.outcome, result.nrlais_status, result.change_request_id) == ("sent_for_approval", "valid", "CR1")
    assert [entry[0] if isinstance(entry, tuple) else entry for entry in registry.log] == [
        "register", "change_request", "commit"]
    _, made, row = registry.log[1]
    # In the staff user's name and with their token; from the source AWE approves at once.
    assert made == {"source_partner_id": land_validate.VALIDATE_SOURCE, "created_by": "Abebe",
                    "bearer_token": "staff-token", "requester_sub": "sub-1"}
    assert row["edit_action"] == "UPDATE" and row["land_size"] == 18250.5


def test_a_land_on_a_form_is_saved_there_without_a_change_request(registry):
    registry.form = "S1"
    result = run()
    assert (result.outcome, result.change_request_id) == ("saved_on_form", None)
    assert registry.log == [("saved_on_form", "valid"), "commit"]


def test_no_answer_changes_nothing(registry):
    registry.fields = None
    assert run().outcome == "no_answer"
    assert registry.log == []


def test_the_registry_refusing_says_why(registry):
    registry.error = G2PRegistryException(code="G2P-REQ-400", message="NRLAIS message: these lands were just "
                                          "approved and are not in the register yet; send it again later")
    with pytest.raises(land_validate.ValidateError, match="^these lands were just approved"):
        run()


def test_values_the_registry_cannot_store_are_refused(registry):
    registry.fields = {**FOUND, "land_size": -1}
    with pytest.raises(land_validate.ValidateError, match="cannot store"):
        run()


def test_off_unless_the_lookup_is_enabled(registry):
    with pytest.raises(land_validate.ValidateError, match="turned off"):
        asyncio.run(land_validate.validate("L1", staff_name="A", bearer_token=None, requester_sub=None, env={}))


def test_the_answer_is_the_registry_envelope():
    ok = land_validate._answer({"outcome": "sent_for_approval"})
    assert ok["response_header"]["response_status"] == "SUCCESS"
    assert ok["response_body"]["response_payload"] == {"outcome": "sent_for_approval"}
    error = land_validate._answer(error="Only a saved land")
    assert error["response_header"]["response_status"] == "ERROR"
    assert error["response_header"]["response_error_message"] == "Only a saved land"
    json.dumps(error)


def test_the_endpoint_needs_the_change_request_permission():
    from iam_core.user_auth.decorators import EndpointMetadataKey

    required = getattr(land_validate.LandValidateController.validate_land, EndpointMetadataKey.REQUIRED_PERMISSIONS)
    assert required == frozenset({"changeRequest:create"})
