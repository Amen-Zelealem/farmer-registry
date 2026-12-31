"""A farmer's Fayda status is written by the registry's NIDP code alone (nidp/fayda_data_enrichment.py)."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.models.enum import ChangeRequestSourceEnum
from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService

from openg2p_registry_farmer_extension.external_integrations.nidp import fayda_data_enrichment as nidp_lookup
from openg2p_registry_farmer_extension.ingestion_pipeline import actor
from openg2p_registry_farmer_extension.external_integrations.nidp import ingest as nidp_ingest
from openg2p_registry_farmer_extension.external_integrations.nrlais import ingest as nrlais_ingest
from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
from openg2p_registry_farmer_extension.external_integrations.pula import updates
from openg2p_registry_farmer_extension.register_domain.services import derivations
from openg2p_registry_farmer_extension.register_domain.services.g2p_intake_form_data_service_farmer import (
    G2PFarmerIntakeFormDataService,
)

STATUS = {"fayda_validated": True, "fayda_response": "PROCESSED", "enrichment_status": "COMPLETED",
          "foundational_id_status": "valid", "fin_expiry_date": "2030-01-01"}
IDENTITY = {"foundational_id": "1234567890123456", "fin": "123456789012"}


def test_a_partners_rows_lose_the_fayda_status():
    assert sections._rows("farmer_identity", [{**IDENTITY, **STATUS}]) == [IDENTITY]


def test_a_pula_update_cannot_claim_a_verified_fan():
    update = {"pula_id": "ET-1", "import_source": "PULA", "section": "farmer_identity",
              "sections": {"farmer_identity": [{**IDENTITY, **STATUS}]}}
    assert updates.prepare_update(update) == ("farmer_identity", [IDENTITY], "PULA")


class _Farmer:
    __tablename__ = "g2p_intake_form_farmers"


def build(monkeypatch, record):
    monkeypatch.setattr(G2PIntakeFormDataService, "_build_intake_row_data",
                        lambda self, payload, cls, *args, **kwargs: dict(record))
    return object.__new__(G2PFarmerIntakeFormDataService)._build_intake_row_data({}, _Farmer, None, "staff")


def test_a_farmer_saved_by_staff_has_no_fayda_status(monkeypatch):
    assert build(monkeypatch, {**IDENTITY, **STATUS}) == IDENTITY


def test_the_worker_keeps_the_status_the_arrival_check_gave(monkeypatch):
    token = actor._ingest_id.set("ingest-1")
    try:
        assert build(monkeypatch, {**IDENTITY, **STATUS}) == {**IDENTITY, **STATUS}
    finally:
        actor._ingest_id.reset(token)


def approve(monkeypatch, change_request, row):
    """The rows a change request is approved with, after keep_registry_results."""
    payload = SimpleNamespace(change_payload=[dict(row)])
    flagged = []

    async def records(change_request, session):
        return payload, payload.change_payload

    monkeypatch.setattr(derivations, "_payload_records", records)
    monkeypatch.setattr(derivations, "flag_modified", lambda value, key: flagged.append(key))
    asyncio.run(derivations.keep_registry_results(change_request, None, nidp_lookup.STATUS_FIELDS))
    return payload.change_payload[0], flagged


def change_request(source, created_by):
    return SimpleNamespace(change_request_source=source, created_by=created_by)


@pytest.mark.parametrize("source, created_by", [
    ("STAFF_PORTAL", "officer"),
    ("STAFF_PORTAL", nidp_ingest.NIDP_ACTOR),  # a Staff API caller may name itself so; not the source
    (ChangeRequestSourceEnum.STAFF_PORTAL, nidp_ingest.NIDP_ACTOR),
    ("PARTNER", "system"),  # the platform's partner worker
    ("INTAKE_FORM", "officer"),
])
def test_approval_drops_the_fayda_status_of_a_change_request_the_registry_did_not_make(
        monkeypatch, source, created_by):
    row, flagged = approve(monkeypatch, change_request(source, created_by),
                           {"internal_record_id": "F1", "edit_action": "UPDATE", **IDENTITY, **STATUS})
    assert row == {"internal_record_id": "F1", "edit_action": "UPDATE", **IDENTITY}
    assert flagged == ["change_payload"]


@pytest.mark.parametrize("source", ["PARTNER", ChangeRequestSourceEnum.PARTNER])
def test_the_dedup_services_own_change_request_keeps_it(monkeypatch, source):
    row, flagged = approve(monkeypatch, change_request(source, nidp_ingest.NIDP_ACTOR),
                           {"internal_record_id": "F1", "edit_action": "UPDATE", **STATUS})
    assert row["fayda_validated"] is True and flagged == []


def test_farmer_approval_runs_the_check_with_the_fayda_status(monkeypatch):
    calls = []

    async def keep(change_request, session, fields):
        calls.append(fields)

    async def nothing(*args):
        return None

    monkeypatch.setattr(derivations, "keep_registry_results", keep)
    monkeypatch.setattr(derivations, "check_household_heads", nothing)
    class Platform:  # the platform domain service the derivations are mixed into
        async def pre_approve(self, change_request, session):
            return None

    service = object.__new__(type("Service", (derivations.FarmerDerivations, Platform), {}))
    monkeypatch.setattr(service, "derive_payload", nothing, raising=False)
    asyncio.run(service.pre_approve(change_request("STAFF_PORTAL", "officer"), None))
    assert calls == [nidp_lookup.STATUS_FIELDS]


def test_the_registrys_change_requests_are_created_with_the_registry_source():
    import inspect

    from openg2p_registry_farmer_extension import awe_change_source

    assert awe_change_source.REGISTRY_SOURCE == ChangeRequestSourceEnum.PARTNER.value
    for function in (nidp_ingest.update_fayda_information, nrlais_ingest.NrlaisIngestService._create_change_request):
        assert "change_request_source=REGISTRY_SOURCE" in inspect.getsource(function)


def test_the_arrival_check_drops_a_sent_status_even_when_off():
    found = {"farmer_identity": [{**IDENTITY, **STATUS}], "farmer_personal_details": [{"first_name": "A",
                                                                                         **STATUS}]}
    nidp_lookup.enrich_fayda(found, env={})
    assert found == {"farmer_identity": [IDENTITY], "farmer_personal_details": [{"first_name": "A"}]}

