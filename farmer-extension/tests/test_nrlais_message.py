"""NRLAIS Partner API messages: only UPDATEs of NRLAIS fields on the farmer's own records."""
import pytest

from openg2p_registry_farmer_extension.nrlais.message import InvalidNrlaisMessage, parse_change, payload_of


def message(**overrides):
    payload = {"farmer_internal_record_id": "F1", "section_id": "farmer_lands",
               "rows": [{"internal_record_id": "L1", "land_size": 1250, "unit": "SQUARE_METER",
                         "nrlais_status": "valid", "nrlais_checked_at": "2026-12-07T10:00:00Z"}]}
    return {**payload, **overrides}


def test_land_update():
    change = parse_change(message())
    assert (change.section_id, change.tab_id, change.record_ids) == ("farmer_lands", "farmer_land_tab", ["L1"])
    assert change.rows[0]["edit_action"] == "UPDATE"


def test_farmer_location_is_never_changed():
    with pytest.raises(InvalidNrlaisMessage, match="not one NRLAIS may change"):
        parse_change(message(section_id="farmer_location",
                             rows=[{"internal_record_id": "F1", "latitude": "9.0", "longitude": "38.7"}]))


def test_payload_of_envelope():
    assert payload_of({"body": {"message": {"payload": {"a": 1}}}}) == {"a": 1}
    assert payload_of({"body": "x"}) is None


@pytest.mark.parametrize("overrides, reason", [
    ({"farmer_internal_record_id": ""}, "farmer_internal_record_id"),
    ({"section_id": "farmer_bank"}, "not one NRLAIS may change"),
    ({"rows": []}, "rows must hold"),
    ({"rows": [{"internal_record_id": "L1", "edit_action": "DELETE", "land_size": 1}]}, "only UPDATE"),
    ({"rows": [{"internal_record_id": "L1", "land_id": "X"}]}, "not allowed"),
    ({"rows": [{"internal_record_id": "L1"}]}, "changes nothing"),
    ({"rows": [{"internal_record_id": "L1", "unit": "HECTARE"}, {"internal_record_id": "L1", "unit": "ACRE"}]},
     "its own internal_record_id"),
    ({"rows": [{"internal_record_id": "L1", "latitude": "9.0"}]}, "not allowed"),
])
def test_refused(overrides, reason):
    with pytest.raises(InvalidNrlaisMessage, match=reason):
        parse_change(message(**overrides))
