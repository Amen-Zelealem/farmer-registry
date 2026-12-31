"""Pula updates to a farmer still on a draft or pending form: saved on the form (pula/ingest.py)."""
import asyncio
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("openg2p_registry_core")

from sqlalchemy import Column, Date, DateTime, MetaData, Numeric, String, Table

from openg2p_registry_farmer_extension.external_integrations.pula import ingest as pula_ingest
from openg2p_registry_farmer_extension.ingestion_pipeline.enricher_services import (
    g2p_farmer_enricher_services as sections,
)
from openg2p_registry_farmer_extension.external_integrations.pula import updates

COLUMNS = Table("t", MetaData(), Column("first_name", String), Column("birth_date", Date),
                Column("nrlais_checked_at", DateTime), Column("land_size", Numeric),
                Column("pula_id", String), Column("internal_record_id", String)).columns


def record(**overrides):
    value = {"pula_id": "ET-1", "import_source": "PULA", "section": "farmer_personal_details",
             "sections": {"farmer_personal_details": [{"first_name": "Abebe"}]}}
    value.update(overrides)
    return value


def test_only_an_update_named_by_pula_id_is_done_on_the_form():
    assert pula_ingest.form_update(record())
    assert not pula_ingest.form_update(record(functional_record_id="FR-1"))  # registered: a change request
    assert not pula_ingest.form_update(record(pula_id=""))
    assert pula_ingest.form_update(record(pula_id=None, foundational_id="1234 5678 9012 3456"))
    new_farmer = {"pula_id": "ET-1", "sections": {"farmer_identity": [{}]}}
    assert not pula_ingest.form_update(new_farmer)  # no "section": a new farmer's intake
    assert not pula_ingest.form_update(None)


def test_an_update_names_its_farmer_by_functional_record_id_or_pula_id():
    assert updates.prepare_update(record())[0] == "farmer_personal_details"
    assert updates.prepare_update(record(pula_id=None, functional_record_id="FR-1"))[2] == "PULA"
    assert updates.prepare_update(record(pula_id=None, fin="123456789012"))[0] == "farmer_personal_details"
    with pytest.raises(ValueError, match="names the farmer"):
        updates.prepare_update(record(pula_id=None))


def test_the_registered_path_still_needs_the_farmer_id():
    session = MagicMock()
    with pytest.raises(ValueError, match="functional_record_id names the registered farmer"):
        sections.G2PDciFarmerUpdateEnricherService().enrich(record(), session)
    session.execute.assert_not_called()


def test_registered_pula_update_uses_the_validated_farmer_id(monkeypatch):
    from openg2p_registry_core.services.g2p_register_change_request_service import G2PRegisterChangeRequestService

    from openg2p_registry_farmer_extension.common import service_token as token_module

    farmer = SimpleNamespace(internal_record_id="farmer-1", pula_id="ET-1")
    section = SimpleNamespace(register_id=pula_ingest.FARMER_REGISTER_ID,
                              section_register_id=pula_ingest.FARMER_REGISTER_ID,
                              section_id="farmer_personal_details")
    session = AsyncMock()
    found = MagicMock()
    found.scalars.return_value.all.return_value = [farmer]
    tab = MagicMock()
    tab.scalar.return_value = "personal"
    session.execute.side_effect = [found, tab]
    session.get.return_value = section
    monkeypatch.setattr(pula_ingest, "check_coded_values", AsyncMock())
    monkeypatch.setattr(pula_ingest, "refuse_pending", AsyncMock())
    monkeypatch.setattr(token_module, "service_token", AsyncMock(return_value="test-token"))
    create = AsyncMock(return_value=SimpleNamespace(change_request_id="change-1"))
    monkeypatch.setattr(G2PRegisterChangeRequestService, "get_component",
                        lambda: SimpleNamespace(create_change_request=create))

    payload = record(functional_record_id=" FR-0000000001 ")
    assert pula_ingest.registered_update(payload)
    assert asyncio.run(pula_ingest.save_change_request(payload, session, "partner", "msg")) == "change-1"
    lookup = session.execute.await_args_list[0].args[0]
    assert "FR-0000000001" in lookup.compile().params.values()
    assert create.await_args.args[0].internal_record_id == "farmer-1"


def test_registered_pula_update_refuses_legacy_id_before_lookup():
    payload = record(functional_record_id="FR-000000000001")
    assert pula_ingest.registered_update(payload)
    assert not pula_ingest.form_update(payload)
    session = AsyncMock()
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="exactly 10 digits"):
        asyncio.run(pula_ingest.save_change_request(payload, session, "partner", "msg"))
    assert session.mock_calls == []


def test_values_become_column_values():
    values = pula_ingest.column_values(
        {"first_name": "Abebe", "birth_date": "1990-02-03", "nrlais_checked_at": "2026-12-01T10:00:00Z",
         "land_size": 2}, COLUMNS)
    assert values["birth_date"] == date(1990, 2, 3)
    assert values["nrlais_checked_at"] == datetime(2026, 12, 1, 10, 0)
    assert (values["first_name"], values["land_size"]) == ("Abebe", 2)
    assert pula_ingest.column_values({"birth_date": ""}, COLUMNS) == {"birth_date": None}


@pytest.mark.parametrize("row, message", [
    ({"pula_id": "ET-2"}, "pula_id is not set by an update"),
    ({"internal_record_id": "x"}, "internal_record_id is not set"),
    ({"birth_date": "03/02/1990"}, "birth_date must be a date"),
])
def test_a_field_is_refused_not_dropped(row, message):
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match=message):
        pula_ingest.column_values(row, COLUMNS)


def test_a_field_the_form_has_no_column_for_is_dropped():
    assert pula_ingest.column_values({"favourite_colour": "red", "first_name": "Abebe"}, COLUMNS) == {
        "first_name": "Abebe"}


def test_phones_and_lands_change_only_rows_the_form_has():
    phone = SimpleNamespace(phone_number="911")
    pairs = pula_ingest.match_rows("farmer_phones", [{"phone_number": "911", "phone_type": "primary"}],
                                   {"911": phone})
    assert pairs == [(phone, {"phone_number": "911", "phone_type": "primary"})]
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="no row with land_id B"):
        pula_ingest.match_rows("farmer_lands", [{"land_id": "A"}, {"land_id": "B"}], {"A": object()})
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="twice"):
        pula_ingest.match_rows("farmer_lands", [{"land_id": "A"}, {"land_id": "A"}], {"A": object()})
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="needs its phone_number"):
        pula_ingest.match_rows("farmer_phones", [{"phone_type": "primary"}], {})


def test_national_ids_are_matched_without_spaces_and_pula_id_as_sent():
    ids = pula_ingest.lookup_ids(record(foundational_id="1234 5678 9012 3456", rid=None, fin=""))
    assert ids == {"pula_id": "ET-1", "foundational_id": "1234567890123456"}
    assert pula_ingest.lookup_ids(record(rid="ET-1234 5678"))["rid"] == "ET12345678"
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="at most 64"):
        pula_ingest.lookup_ids(record(rid="9" * 65))


def farmer(record_id, pula_id=None):
    return SimpleNamespace(internal_record_id=record_id, pula_id=pula_id)


def test_the_ids_must_name_one_farmer_with_the_same_mavuno_id():
    ids = {"pula_id": "ET-1", "foundational_id": "1234567890123456"}
    form_row = farmer("F-1")
    # Found by both ids: one farmer.
    assert pula_ingest.one_farmer([("form", form_row), ("form", form_row)], ids) == ("form", form_row)
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="no registered farmer"):
        pula_ingest.one_farmer([], ids)
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="more than one farmer"):
        pula_ingest.one_farmer([("form", farmer("F-1")), ("registered", farmer("R-2"))], ids)
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="has pula_id ET-9, not ET-1"):
        pula_ingest.one_farmer([("form", farmer("F-1", "ET-9"))], ids)


def test_an_update_named_by_functional_record_id_is_a_change_request_here():
    assert pula_ingest.registered_update(record(functional_record_id="FR-1"))
    assert not pula_ingest.registered_update(record())  # named by pula_id: on the form
    assert not pula_ingest.registered_update(record(functional_record_id="  "))
    assert not pula_ingest.registered_update({"functional_record_id": "FR-1", "sections": {}})  # no "section"
    assert not pula_ingest.registered_update(None)


def test_change_rows_change_the_farmer_for_its_own_section():
    rows = pula_ingest.change_rows("farmer_personal_details", [{"first_name": "Abebe"}], "F1", {})
    assert rows == [{"first_name": "Abebe", "internal_record_id": "F1", "edit_action": "UPDATE"}]
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="one row changes the farmer"):
        pula_ingest.change_rows("farmer_personal_details", [{"first_name": "A"}, {"first_name": "B"}], "F1", {})


def test_change_rows_change_a_known_phone_and_add_a_new_one():
    rows = pula_ingest.change_rows("farmer_phones", [{"phone_number": "911"}, {"phone_number": "922"}],
                                   "F1", {"911": "P1"})
    assert rows[0] == {"phone_number": "911", "internal_record_id": "P1", "edit_action": "UPDATE"}
    assert rows[1]["edit_action"] == "ADD" and rows[1]["link_internal_record_id"] == "F1"
    assert rows[1]["internal_record_id"] not in ("P1", "F1")


def test_change_rows_refuse_a_protected_field():
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="pula_id is not set by an update"):
        pula_ingest.change_rows("farmer_identity", [{"pula_id": "ET-2"}], "F1", {})
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="internal_record_id"):
        pula_ingest.change_rows("farmer_lands", [{"land_id": "A", "internal_record_id": "X"}], "F1", {})


# --- A land the form does not have is added to it --------------------------------------------------


def test_with_added_a_land_the_form_lacks_is_kept_for_adding():
    known = object()
    added = []
    rows = [{"land_id": "A", "land_size": 2}, {"land_id": "B"}]
    assert pula_ingest.match_rows("farmer_lands", rows, {"A": known}, added=added) == [(known, rows[0])]
    assert added == [{"land_id": "B"}]
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="twice"):
        pula_ingest.match_rows("farmer_lands", [{"land_id": "B"}, {"land_id": "B"}], {}, added=[])


def test_a_land_without_a_land_id_is_refused_not_added_again_on_each_update():
    # Pula names a land by its land id alone: a land without one could never be matched later.
    for added in (None, []):
        with pytest.raises(pula_ingest.InvalidPulaUpdate, match="needs its land_id"):
            pula_ingest.match_rows("farmer_lands", [{"land_id": "A"}, {"land_size": 3}], {"A": object()},
                                   added=added)
        assert not added


def test_a_new_land_is_a_form_row_of_the_farmer_looked_up_in_nrlais(monkeypatch):
    from openg2p_registry_farmer_extension.external_integrations.nrlais import land_data_enrichment as enrichment
    from openg2p_registry_farmer_extension.register_domain.models import G2PIntakeFormLand

    asked = []

    def enrich(sections, source, message_id):
        asked.append((source, message_id, [dict(row) for row in sections["farmer_lands"]]))
        sections["farmer_lands"][0].update(nrlais_status="valid", land_size=12500, unit="SQUARE_METER")
        return sections

    monkeypatch.setattr(enrichment, "enrich_land", enrich)
    session = MagicMock()
    form = SimpleNamespace(submission_id="S-1", application_reference="APP-1")
    out = asyncio.run(pula_ingest.add_lands([{"land_id": "B", "land_size": 2}], form,
                                            SimpleNamespace(internal_record_id="F-1"), "msg-1", session))
    (land, values), = out
    assert isinstance(land, G2PIntakeFormLand)
    assert (land.submission_id, land.application_reference, land.link_internal_record_id) == ("S-1", "APP-1", "F-1")
    assert (land.created_by, land.last_approved_by, land.record_status) == (pula_ingest.PULA_ACTOR,) * 2 + ("ACTIVE",)
    assert land.internal_record_id == asked[0][2][0]["internal_record_id"]
    assert asked[0][:2] == ("PULA", "msg-1")
    assert values == {"land_id": "B", "land_size": 12500, "unit": "SQUARE_METER", "nrlais_status": "valid"}
    session.add.assert_called_once_with(land)


def test_a_land_update_on_a_draft_changes_one_land_and_adds_another(monkeypatch):
    from openg2p_registry_farmer_extension.external_integrations.nrlais import land_data_enrichment as enrichment

    farmer_row = SimpleNamespace(internal_record_id="F-1", pula_id="ET-1")
    form = SimpleNamespace(submission_id="S-1", application_reference="APP-1", approval_status="PENDING")
    existing = SimpleNamespace(land_id="A", land_size=1, unit="HECTARE", area_in_hectare=1)
    registered, on_forms, lands = MagicMock(), MagicMock(), MagicMock()
    registered.scalars.return_value.all.return_value = []
    on_forms.all.return_value = [(farmer_row, form)]
    lands.scalars.return_value.all.return_value = [existing]
    session = AsyncMock()
    session.add = MagicMock()
    session.execute.side_effect = [registered, on_forms, lands]
    session.get.return_value = SimpleNamespace(section_register_id="land")
    checked = []

    async def check(register, records, what):
        checked.append((register, [dict(r) for r in records]))

    monkeypatch.setattr(pula_ingest, "check_coded_values", check)
    monkeypatch.setattr(pula_ingest, "store_documents", lambda values, *args: values)
    monkeypatch.setattr(enrichment, "enrich_land", lambda sections, *args: sections)
    update = record(section="farmer_lands", sections={"farmer_lands": [
        {"land_id": "A", "land_size": 3}, {"land_id": "B", "land_size": 2, "unit": "HECTARE"}]})

    assert asyncio.run(pula_ingest.save_on_form(update, session, "msg-1")) == "S-1"
    assert (existing.land_size, existing.area_in_hectare) == (3, 3)
    (new_land,), _ = session.add.call_args
    assert (new_land.land_id, new_land.land_size, new_land.link_internal_record_id) == ("B", 2, "F-1")
    assert new_land.area_in_hectare == 2
    assert checked == [("Land", [{"land_size": 3, "land_id": "A"}, {"land_id": "B", "land_size": 2,
                                                                    "unit": "HECTARE"}])]


def test_a_phone_the_draft_lacks_is_still_refused():
    with pytest.raises(pula_ingest.InvalidPulaUpdate, match="no row with phone_number 922"):
        pula_ingest.match_rows("farmer_phones", [{"phone_number": "922"}], {})
