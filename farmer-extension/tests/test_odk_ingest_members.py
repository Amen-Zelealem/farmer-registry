"""The connector's one message becomes one ingest per farmer."""
import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_farmer_extension.ingestion_pipeline.signed_ingest import member_envelopes


def envelope(flag="yes"):
    return {"body": {"header": {"sender_id": "connector", "message_id": "m-1", "signature": "s"},
                     "message": {"payload": {
                         "meta": {"instanceID": "uuid:main"},
                         "other_farmers_in_hh": {
                             "other_farmers_in_hh_section": {"other_farmer_information": flag},
                             "other_farmers_repeat": [{}, {}]}}}}}


def test_each_additional_farmer_gets_a_message_of_their_own():
    sent = envelope()
    made = member_envelopes(sent)
    assert [m["body"]["header"]["message_id"] for m in made] == ["m-1-farmer-1", "m-1-farmer-2"]
    assert [m["body"]["message"]["payload"]["meta"]["instanceID"] for m in made] == [
        "uuid:main#farmer-1", "uuid:main#farmer-2"]
    assert sent["body"]["header"]["message_id"] == "m-1"  # the signed message is not changed


def test_a_message_without_additional_farmers_makes_none():
    assert member_envelopes(envelope("no")) == []
    assert member_envelopes({"body": {"header": {"message_id": "m"}, "message": {}}}) == []


def test_the_service_ingests_each_farmer_once_and_again_after_a_failure(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from openg2p_registry_core.services.g2p_ingest_service import G2PIngestService
    from openg2p_registry_farmer_extension.ingestion_pipeline import ODK_DATA_MODEL
    from openg2p_registry_farmer_extension.ingestion_pipeline import signed_ingest as ingest

    stored, fail = {}, {"m-1-farmer-2"}
    model = SimpleNamespace(data_model_id=ODK_DATA_MODEL, data_model_mnemonic="ODK",
                            response_template_document_id=None)

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *error):
            return False

        async def execute(self, statement):
            return None

        async def get(self, payload_model, ingest_id):
            return SimpleNamespace(raw_data_json=stored[ingest_id])

    async def data_model(self, data, mnemonic, session):
        return model

    async def matched(self, data_model_id, data, session):
        return SimpleNamespace(partner_id="connector"), "s", "p", None

    async def first(session, partner_id, data_model_id, message_id):
        if message_id in stored:
            return SimpleNamespace(ingest_id=message_id, ingest_correlation_id="c-" + message_id)

    async def platform_ingest(self, mnemonic, data, **kwargs):
        message_id = data["body"]["header"]["message_id"]
        if message_id in fail:
            raise RuntimeError("database away")
        stored[message_id] = data
        return "c-" + message_id, None

    monkeypatch.setattr(ingest, "get_async_session_maker", lambda: Session)
    monkeypatch.setattr(ingest.SignedIngestService, "_get_data_model", data_model)
    monkeypatch.setattr(ingest.SignedIngestService, "_match_model_signature_pattern", matched)
    monkeypatch.setattr(ingest.SignedIngestService, "_match_message_id_pattern",
                        lambda self, data, key: data["body"]["header"]["message_id"])
    monkeypatch.setattr(ingest.SignedIngestService, "_first_ingest", staticmethod(first))
    monkeypatch.setattr(G2PIngestService, "ingest_data", platform_ingest)
    service = object.__new__(ingest.SignedIngestService)

    with pytest.raises(RuntimeError):
        asyncio.run(service.ingest_data(None, envelope()))
    assert sorted(stored) == ["m-1", "m-1-farmer-1"]
    fail.clear()
    correlation, _ = asyncio.run(service.ingest_data(None, envelope()))  # the connector's retry
    assert correlation == "c-m-1"
    assert sorted(stored) == ["m-1", "m-1-farmer-1", "m-1-farmer-2"]
