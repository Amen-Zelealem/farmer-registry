"""A land's NRLAIS result is written by NRLAIS alone, and a new Land ID clears it (nrlais/lookup.py)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
from openg2p_registry_core.services.g2p_register_change_request_service import G2PRegisterChangeRequestService
from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService

from openg2p_registry_farmer_extension.external_integrations.nrlais import land_data_enrichment as enrichment, lookup as land_lookup
from openg2p_registry_farmer_extension.ingestion_pipeline import actor
from openg2p_registry_farmer_extension.external_integrations.nrlais import ingest as nrlais_ingest
from openg2p_registry_farmer_extension.external_integrations.pula import ingest as pula_ingest
from openg2p_registry_farmer_extension.common import service_token as token_module
from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
from openg2p_registry_farmer_extension.external_integrations.pula import updates
from openg2p_registry_farmer_extension.register_domain.services import derivations
from openg2p_registry_farmer_extension.register_domain.services.g2p_intake_form_data_service_farmer import (
    G2PFarmerIntakeFormDataService,
    without_stale_nrlais,
)

RESULT = {"nrlais_status": "valid", "nrlais_checked_at": "2026-12-11T10:00:00Z", "shape_type": "POLYGON",
          "shape_coordinates_json": {"type": "Polygon", "coordinates": []}}
LAND = {"land_id": "UP-1", "land_size": 2, "unit": "HECTARE"}


@pytest.fixture
def ingesting():
    token = actor._ingest_id.set("ingest-1")
    yield
    actor._ingest_id.reset(token)


# --- A partner's rows ----------------------------------------------------------------------


def test_a_partners_land_rows_lose_the_nrlais_result():
    assert sections._rows("farmer_lands", [{**LAND, **RESULT}]) == [LAND]


def test_other_sections_are_left_as_they_are():
    row = {"first_name": "Abebe", "nrlais_status": "valid"}
    assert sections._rows("farmer_personal_details", [row]) == [row]


def test_a_pula_land_update_loses_the_nrlais_result():
    update = {"pula_id": "ET-1", "import_source": "PULA", "section": "farmer_lands",
              "sections": {"farmer_lands": [{**LAND, **RESULT}]}}
    assert updates.prepare_update(update) == ("farmer_lands", [LAND], "PULA")


# --- A form's land, saved by staff, a file import or the worker -------------------------------


class _Land:
    __tablename__ = "g2p_intake_form_lands"


class _Phone:
    __tablename__ = "g2p_intake_form_farmer_phones"


def build(monkeypatch, intake_class, record):
    monkeypatch.setattr(G2PIntakeFormDataService, "_build_intake_row_data",
                        lambda self, payload, cls, *args, **kwargs: dict(record))
    service = object.__new__(G2PFarmerIntakeFormDataService)
    return service._build_intake_row_data({}, intake_class, None, "staff")


def test_a_land_saved_by_staff_has_no_nrlais_result(monkeypatch):
    assert build(monkeypatch, _Land, {**LAND, **RESULT}) == LAND


def test_the_worker_keeps_the_result_the_lookup_gave(monkeypatch, ingesting):
    assert build(monkeypatch, _Land, {**LAND, **RESULT}) == {**LAND, **RESULT}


def test_other_rows_are_saved_as_they_are(monkeypatch):
    assert build(monkeypatch, _Phone, {"phone_number": "911", "nrlais_status": "x"})["nrlais_status"] == "x"


def test_a_staff_save_keeps_the_stored_result_and_a_new_land_id_clears_it():
    stored = SimpleNamespace(land_id="UP-1", nrlais_status="valid")
    assert without_stale_nrlais(stored, dict(LAND)) == LAND
    assert without_stale_nrlais(stored, {**LAND, "land_id": "UP-2"}) == {
        **LAND, "land_id": "UP-2", **dict.fromkeys(land_lookup.NRLAIS_RESULT)}


# --- Change requests -------------------------------------------------------------------------


def request(**row):
    return ChangeRequestRequestPayload(
        register_id="farmer", tab_id="farmer_land_tab", section_id="farmer_lands", section_register_id="land",
        internal_record_id="F1", change_payload=[ChangePayload(internal_record_id="L1", edit_action="UPDATE",
                                                               **row)])


def keep(monkeypatch, source, created_by, row):
    payload = SimpleNamespace(change_payload=[dict(row)])

    async def records(change_request, session):
        return payload, payload.change_payload

    monkeypatch.setattr(derivations, "_payload_records", records)
    monkeypatch.setattr(derivations, "flag_modified", lambda value, key: None)
    asyncio.run(derivations.keep_registry_results(
        SimpleNamespace(change_request_source=source, created_by=created_by), None, land_lookup.NRLAIS_RESULT))
    return payload.change_payload[0]


def test_approval_drops_the_nrlais_result_of_a_staff_change_request(monkeypatch):
    row = {"internal_record_id": "L1", "edit_action": "UPDATE", **LAND, **RESULT}
    assert keep(monkeypatch, "STAFF_PORTAL", nrlais_ingest.NRLAIS_ACTOR, row) == {
        "internal_record_id": "L1", "edit_action": "UPDATE", **LAND}


@pytest.mark.parametrize("created_by", [nrlais_ingest.NRLAIS_ACTOR, "Validate officer", "Pula"])
def test_the_registrys_own_land_change_requests_keep_it(monkeypatch, created_by):
    row = {"internal_record_id": "L1", "edit_action": "UPDATE", **RESULT}
    assert keep(monkeypatch, "PARTNER", created_by, row)["nrlais_status"] == "valid"


def test_land_approval_drops_it_before_the_land_id_check(monkeypatch):
    calls = []

    async def keep_results(change_request, session, fields):
        calls.append(("keep", fields))

    async def clear(change_request, session):
        calls.append(("clear", None))

    async def nothing(*args):
        return None

    monkeypatch.setattr(derivations, "keep_registry_results", keep_results)
    monkeypatch.setattr(derivations, "clear_stale_nrlais", clear)
    class Platform:  # the platform domain service the derivations are mixed into
        async def pre_approve(self, change_request, session):
            return None

    service = object.__new__(type("Service", (derivations.LandDerivations, Platform), {}))
    monkeypatch.setattr(service, "derive_payload", nothing, raising=False)
    asyncio.run(service.pre_approve(SimpleNamespace(), None))
    assert calls == [("keep", land_lookup.NRLAIS_RESULT), ("clear", None)]


def test_nrlais_messages_and_validate_create_theirs_as_nrlais(monkeypatch):
    inside = []

    async def create(payload, **kwargs):
        inside.append(kwargs.get("change_request_source") == "PARTNER")
        return SimpleNamespace(change_request_id="CR-1")

    monkeypatch.setattr(G2PRegisterChangeRequestService, "get_component",
                        lambda: SimpleNamespace(create_change_request=create))
    session = AsyncMock()
    found = MagicMock()
    found.scalar_one_or_none.return_value = SimpleNamespace(register_id="farmer", section_register_id="land")
    session.execute.return_value = found
    change = nrlais_ingest.parse_change({"farmer_internal_record_id": "F1", "section_id": "farmer_lands",
                                         "rows": [{"internal_record_id": "L1", "nrlais_status": "valid"}]})
    assert asyncio.run(nrlais_ingest.NrlaisIngestService._create_change_request(
        change, session, source_partner_id="nrlais", created_by="NRLAIS", bearer_token=None,
        requester_sub=None)) == "CR-1"
    assert inside == [True]


def test_a_pula_land_update_keeps_only_what_the_lookup_gave(monkeypatch):
    farmer = SimpleNamespace(internal_record_id="F1", pula_id="ET-1")
    session = AsyncMock()
    farmers, current, tab = MagicMock(), [("L1", "UP-1")], MagicMock()
    farmers.scalars.return_value.all.return_value = [farmer]
    tab.scalar.return_value = "farmer_land_tab"
    session.execute.side_effect = [farmers, current, tab]
    session.get.return_value = SimpleNamespace(register_id="farmer", section_register_id="land",
                                               section_id="farmer_lands")
    monkeypatch.setattr(pula_ingest, "check_coded_values", AsyncMock())
    monkeypatch.setattr(pula_ingest, "refuse_pending", AsyncMock())
    monkeypatch.setattr(pula_ingest, "store_documents", lambda value, *args: value)
    monkeypatch.setattr(token_module, "service_token", AsyncMock(return_value="token"))
    looked_up = []

    def enrich(found, *args):
        looked_up.append([dict(row) for row in found["farmer_lands"]])
        found["farmer_lands"][0]["nrlais_status"] = "invalid"
        return found

    monkeypatch.setattr(enrichment, "enrich_land", enrich)
    sent = []

    async def create(payload, **kwargs):
        sent.append((kwargs.get("change_request_source") == "PARTNER",
                     payload.change_payload[0].model_dump(exclude_none=True)))
        return SimpleNamespace(change_request_id="CR-1")

    monkeypatch.setattr(G2PRegisterChangeRequestService, "get_component",
                        lambda: SimpleNamespace(create_change_request=create))
    update = {"functional_record_id": "FR-0000000001", "pula_id": "ET-1", "import_source": "PULA",
              "section": "farmer_lands", "sections": {"farmer_lands": [{**LAND, **RESULT}]}}

    assert asyncio.run(pula_ingest.save_change_request(update, session, "pula", "msg-1")) == "CR-1"
    assert "nrlais_status" not in looked_up[0][0]  # Pula's own "valid" never got this far
    trusted, row = sent[0]
    assert trusted and row["nrlais_status"] == "invalid" and row["internal_record_id"] == "L1"


# --- Approval of a land change request ---------------------------------------------------------


class Lands:
    def __init__(self, **lands):
        self.lands = lands

    async def get(self, _model, record_id):
        return self.lands.get(record_id)


def stale(rows, **lands):
    return asyncio.run(land_lookup.stale_in_register(rows, Lands(**lands)))


def test_approval_clears_the_result_of_a_land_given_another_land_id():
    rows = [{"internal_record_id": "L1", "edit_action": "UPDATE", "land_id": "UP-2", "land_size": 3}]
    assert stale(rows, L1=SimpleNamespace(land_id="UP-1", nrlais_status="valid"))
    assert rows == [{"internal_record_id": "L1", "edit_action": "UPDATE", "land_id": "UP-2", "land_size": 3,
                     **dict.fromkeys(land_lookup.NRLAIS_RESULT)}]


@pytest.mark.parametrize("row", [
    {"internal_record_id": "L1", "edit_action": "UPDATE", "land_id": " UP-1 "},  # the same id
    {"internal_record_id": "L1", "edit_action": "UPDATE", "land_size": 3},  # no id given
    {"internal_record_id": "L9", "edit_action": "ADD", "land_id": "UP-2"},  # a new land
    {"internal_record_id": "L2", "edit_action": "UPDATE", "land_id": "UP-2"},  # nothing stored to clear
])
def test_approval_leaves_other_changes_alone(row):
    rows = [dict(row)]
    assert not stale(rows, L1=SimpleNamespace(land_id="UP-1", nrlais_status="valid"),
                     L2=SimpleNamespace(land_id="UP-1", nrlais_status=None))
    assert rows == [row]


def test_land_derivations_clear_it_before_approval(monkeypatch):
    payload = SimpleNamespace(change_payload=[
        {"internal_record_id": "L1", "edit_action": "UPDATE", "land_id": "UP-2", "nrlais_status": "valid"}])
    marked = []

    async def records(change_request, session):
        return payload, payload.change_payload

    monkeypatch.setattr(derivations, "_payload_records", records)
    monkeypatch.setattr(derivations, "flag_modified", lambda value, key: marked.append((value, key)))
    asyncio.run(derivations.clear_stale_nrlais(None, Lands(L1=SimpleNamespace(land_id="UP-1",
                                                                              nrlais_status="valid"))))
    assert payload.change_payload[0]["nrlais_status"] is None
    assert marked == [(payload, "change_payload")]
