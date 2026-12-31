"""NRLAIS results for lands that are not approved yet: saved on their form, not as a change request."""
import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_farmer_extension.external_integrations.nrlais import ingest as nrlais_ingest
from openg2p_registry_farmer_extension.common.records import InvalidFormValue
from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import (
    NrlaisIngestService,
    parse_change,
)
from openg2p_registry_farmer_extension.register_domain.services.g2p_intake_form_data_service_farmer import (
    without_stale_nrlais,
)
from openg2p_registry_farmer_extension.schema_compat import land_candidates_statements

VALUES = {"land_size": 12500, "unit": "SQUARE_METER", "nrlais_status": "valid",
          "nrlais_checked_at": "2026-12-11T10:00:00Z", "shape_coordinates_json": '{"type": "Polygon"}'}


def land(record_id="L1", submission="S1"):
    return SimpleNamespace(internal_record_id=record_id, submission_id=submission, land_size=1, unit="HECTARE",
                           area_in_hectare=1, land_id="X")


def form(approval="PENDING", ingest="NOT_APPLICABLE"):
    return SimpleNamespace(approval_status=approval, register_ingest_process_status=ingest)


class Session:
    """Answers the register query, then the forms query."""

    def __init__(self, registered, on_forms):
        self.answers = [
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: registered)),
            SimpleNamespace(all=lambda: on_forms),
        ]

    async def execute(self, *_args):
        return self.answers.pop(0)


@pytest.fixture(autouse=True)
def coded_values(monkeypatch):
    """The form save's Master Data check (form_values.check_coded_values), without Master Data:
    records what it was asked, and refuses what `refuse` names."""
    asked, refuse = [], {}

    async def check(register, records, what):
        asked.append((register, records))
        if refuse:
            raise InvalidFormValue(f"{what}: {refuse['message']}")

    monkeypatch.setattr(nrlais_ingest, "check_coded_values", check)
    return SimpleNamespace(asked=asked, refuse=refuse)


def save(registered, on_forms, *record_ids):
    change = parse_change({"farmer_internal_record_id": "F1", "section_id": "farmer_lands",
                           "rows": [{"internal_record_id": i, **VALUES} for i in record_ids or ("L1",)]})
    return asyncio.run(NrlaisIngestService._save_on_form(change, Session(registered, on_forms)))


def refused(*args):
    with pytest.raises(G2PRegistryException) as error:
        save(*args)
    return error.value.message


def test_a_land_of_the_register_still_needs_a_change_request():
    assert save(["L1"], []) is None


def test_a_land_on_a_pending_form_is_saved_there():
    row = land()
    assert save([], [(row, form())]) == "S1"
    assert (row.land_size, row.unit, row.area_in_hectare) == (12500, "SQUARE_METER", 1.25)
    assert row.nrlais_status == "valid"
    assert row.nrlais_checked_at == datetime(2026, 12, 11, 10, tzinfo=UTC)
    assert row.shape_coordinates_json == {"type": "Polygon"}
    assert row.land_id == "X"


def test_a_land_on_a_form_has_its_coded_values_checked(coded_values):
    row = land()
    save([], [(row, form())])
    (register, records), = coded_values.asked
    assert register == "Land" and records[0]["unit"] == "SQUARE_METER"


def test_a_coded_value_not_on_its_list_is_refused_and_the_form_unchanged(coded_values):
    coded_values.refuse["message"] = "Unit FURLONG is not on its list"
    row = land()
    assert "FURLONG" in refused([], [(row, form())])
    assert row.land_size == 1


def test_a_form_approved_meanwhile_is_to_be_sent_again():
    row = land()
    assert "send it again later" in refused([], [(row, form("APPROVED", "PENDING"))])
    assert row.land_size == 1


@pytest.mark.parametrize("decided", ["REJECTED", "CANCELLED"])
def test_a_form_turned_down_is_not_changed(decided):
    row = land()
    assert "nor on a form awaiting approval" in refused([], [(row, form(decided))])
    assert row.land_size == 1


def test_an_unknown_land_is_refused():
    assert "['L1']" in refused([], [])


def test_lands_of_two_forms_or_of_a_form_and_the_register_are_refused():
    refused([], [(land("L1", "S1"), form()), (land("L2", "S2"), form())], "L1", "L2")
    refused(["L1"], [(land("L2"), form())], "L1", "L2")


def test_a_changed_land_id_clears_the_nrlais_result():
    checked = SimpleNamespace(land_id="X", nrlais_status="valid")
    cleared = without_stale_nrlais(checked, {"land_id": "Y", "land_size": 2, "nrlais_status": "valid"})
    assert cleared["nrlais_status"] is None and cleared["shape_coordinates_json"] is None
    assert (cleared["land_id"], cleared["land_size"]) == ("Y", 2)


@pytest.mark.parametrize("status, record", [
    ("valid", {"land_id": " X "}), ("valid", {"land_size": 2}), (None, {"land_id": "Y"})])
def test_otherwise_the_nrlais_result_stays(status, record):
    assert without_stale_nrlais(SimpleNamespace(land_id="X", nrlais_status=status), record) is record


def test_a_save_from_an_older_page_keeps_the_stored_nrlais_result():
    checked = SimpleNamespace(land_id="X", nrlais_status="valid")
    stale = {"land_id": "X", "land_size": 2, "nrlais_status": None, "shape_type": None, "remark": "r"}
    assert without_stale_nrlais(checked, stale) == {"land_id": "X", "land_size": 2, "remark": "r"}
    assert without_stale_nrlais(checked, {"nrlais_checked_at": None}) == {}


def test_the_view_lists_register_and_pending_lands():
    view = land_candidates_statements()[0]
    registered, pending = view.split("UNION ALL")
    assert "g2p_register_lands" in registered and "g2p_intake_form_lands" in pending
    assert "approval_status = 'PENDING'" in pending
