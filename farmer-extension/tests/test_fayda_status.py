"""A farmer's Fayda status is written by the registry's NIDP code alone (nidp_lookup.py)."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.schemas import ChangePayload, ChangeRequestRequestPayload
from openg2p_registry_core.services.g2p_register_change_request_service import G2PRegisterChangeRequestService
from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService

from openg2p_registry_farmer_extension import nidp_lookup
from openg2p_registry_farmer_extension.awe_change_source import marked
from openg2p_registry_farmer_extension.ingestion_pipeline import actor, nidp_ingest, nrlais_ingest
from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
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
    assert sections.prepare_update(update) == ("farmer_identity", [IDENTITY], "PULA")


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


@pytest.fixture
def created(monkeypatch):
    sent = []

    async def create(self, payload, *args, **kwargs):
        sent.append(payload.change_payload[0].model_dump(exclude_none=True))
        return SimpleNamespace(change_request_id="CR-1")

    monkeypatch.setattr(G2PRegisterChangeRequestService, "create_change_request", create)
    for _ in range(2):  # each twice, in either order: each wraps once
        nidp_ingest.install_status_guard()
        nrlais_ingest.install_result_guard()
    return sent


def create_change_request(**row):
    payload = ChangeRequestRequestPayload(
        register_id="farmer", tab_id="farmer_farmer_tab", section_id="farmer_identity",
        section_register_id="farmer", internal_record_id="F1",
        change_payload=[ChangePayload(internal_record_id="F1", edit_action="UPDATE", **row)])
    service = object.__new__(G2PRegisterChangeRequestService)
    return asyncio.run(service.create_change_request(payload, created_by="officer"))


def test_a_change_request_loses_the_fayda_status(created):
    create_change_request(**IDENTITY, **STATUS)
    assert created == [{"internal_record_id": "F1", "edit_action": "UPDATE", **IDENTITY}]
    assert G2PRegisterChangeRequestService.create_change_request._oan_guards == {"fayda_status", "nrlais_result"}


def test_the_dedup_services_own_change_request_keeps_it(created):
    with marked("NIDP"):
        create_change_request(**STATUS)
    assert created[0]["fayda_validated"] is True
    with marked("NRLAIS"):  # another source's mark is not NIDP's
        create_change_request(**STATUS)
    assert "fayda_validated" not in created[1]


def test_the_arrival_check_drops_a_sent_status_even_when_off():
    found = {"farmer_identity": [{**IDENTITY, **STATUS}], "farmer_personal_details": [{"first_name": "A",
                                                                                         **STATUS}]}
    nidp_lookup.enrich_fayda(found, env={})
    assert found == {"farmer_identity": [IDENTITY], "farmer_personal_details": [{"first_name": "A"}]}


class _FormSession:
    """The dedup service's result saved on a form: the farmer read, the columns, the update."""

    def __init__(self, draft_status):
        self.farmer = {"internal_record_id": "R1", "submission_id": "S1", "form_approval_status": "PENDING",
                       "form_draft_status": draft_status, "record_image_document_id": "doc-1"}
        self.updates = []

    async def execute(self, statement, params=None):
        sql = str(statement)
        if "FOR UPDATE" in sql:
            return SimpleNamespace(mappings=lambda: SimpleNamespace(first=lambda: self.farmer))
        if "information_schema" in sql:
            columns = ["first_name", "fayda_validated", "fayda_response", "enrichment_remark"]
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: columns))
        self.updates.append(params)


def _dedup_result(verdict):
    from openg2p_registry_farmer_extension.ingestion_pipeline.nidp_message import FaydaResult

    profile = {"first_name": "Abebe"} if verdict == "verified" else {}
    return FaydaResult("R1", "1234567890123456", "foundational_id", verdict, profile,
                       {"fayda_validated": verdict == "verified", "fayda_response": "PROCESSED"}, None)


def _save_on_form(monkeypatch, draft_status, verdict):
    async def no_check(*args):
        return None
    monkeypatch.setattr(nidp_ingest, "_check_ids", no_check)
    session = _FormSession(draft_status)
    assert asyncio.run(nidp_ingest.save_on_form(_dedup_result(verdict), session)).endswith("S1")
    return session.updates[0]


def test_the_dedup_service_writes_a_draft_and_nidp_is_asked_again_on_submission(monkeypatch):
    from openg2p_registry_farmer_extension.fayda_recheck import DRAFT_REMARK

    written = _save_on_form(monkeypatch, "DRAFT", "verified")
    assert written["v_first_name"] == "Abebe" and written["v_fayda_validated"] is True
    assert written["v_enrichment_remark"] == DRAFT_REMARK


def test_the_dedup_services_result_on_a_submitted_form_is_final(monkeypatch):
    written = _save_on_form(monkeypatch, "FINAL", "verified")
    assert written["v_first_name"] == "Abebe" and "v_enrichment_remark" not in written


def test_a_draft_not_verified_is_not_marked_for_a_second_ask(monkeypatch):
    assert "v_enrichment_remark" not in _save_on_form(monkeypatch, "DRAFT", "invalid")
