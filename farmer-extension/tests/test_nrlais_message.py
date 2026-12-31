"""NRLAIS Partner API messages: only UPDATEs of NRLAIS fields on the farmer's own records."""
import pytest

from openg2p_registry_farmer_extension.common.helper import (
    MAX_MESSAGE_BYTES,
    InvalidNrlaisMessage,
    check_size,
    payload_of,
)
from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import (
    MAX_SHAPE_BYTES,
    parse_change,
)

SQUARE = {"type": "Polygon", "coordinates": [[[38.7, 9.0], [38.8, 9.0], [38.8, 9.1], [38.7, 9.0]]]}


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


def dci(*records):
    return {"body": {"message": {"search_response": [{"data": {"reg_records": list(records)}}]}}}


def test_payload_of_dci_message():
    assert payload_of(dci({"a": 1})) == {"a": 1}


@pytest.mark.parametrize("envelope", [{"body": "x"}, {"body": {"message": {"payload": {"a": 1}}}}, None,
                                      dci(), dci({"a": 1}, {"b": 2})])
def test_a_message_without_exactly_one_dci_record_is_refused(envelope):
    with pytest.raises(InvalidNrlaisMessage, match="reg_records"):
        payload_of(envelope)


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
    ({"farmer_internal_record_id": "F" * 101}, "farmer_internal_record_id"),
    ({"rows": [{"internal_record_id": "L" * 101, "unit": "HECTARE"}]}, "its own internal_record_id"),
    ({"rows": [{"internal_record_id": "L1", "land_size": "1250"}]}, "land_size must be a number"),
    ({"rows": [{"internal_record_id": "L1", "land_size": True}]}, "land_size must be a number"),
    ({"rows": [{"internal_record_id": "L1", "land_size": -1}]}, "land_size must be a number"),
    ({"rows": [{"internal_record_id": "L1", "land_size": float("nan")}]}, "land_size must be a number"),
    ({"rows": [{"internal_record_id": "L1", "unit": 7}]}, "unit must be text"),
    ({"rows": [{"internal_record_id": "L1", "unit": ["HECTARE"]}]}, "unit must be text"),
    ({"rows": [{"internal_record_id": "L1", "nrlais_status": "x" * 101}]}, "nrlais_status must be text"),
    ({"rows": [{"internal_record_id": "L1", "nrlais_checked_at": "yesterday"}]}, "ISO 8601"),
    ({"rows": [{"internal_record_id": "L1", "shape_coordinates_json": 5}]}, "GeoJSON text or an object"),
    ({"rows": [{"internal_record_id": "L1", "shape_coordinates_json": "{not json"}]}, "not valid JSON"),
    ({"rows": [{"internal_record_id": "L1", "shape_coordinates_json": "[1, 2]"}]}, "GeoJSON object"),
    ({"rows": [{"internal_record_id": "L1", "shape_coordinates_json": " " * MAX_SHAPE_BYTES + "{}"}]},
     "larger than"),
    ({"rows": [{"internal_record_id": "L1",
                "shape_coordinates_json": {"type": "Polygon", "coordinates": [[[0, 0]] * 50000]}}]}, "larger than"),
])
def test_refused(overrides, reason):
    with pytest.raises(InvalidNrlaisMessage, match=reason):
        parse_change(message(**overrides))


def test_field_values_of_the_right_type():
    change = parse_change(message(rows=[{
        "internal_record_id": "L1", "land_size": 0.5, "unit": "HECTARE", "current_land_use": None,
        "shape_type": "Polygon", "shape_coordinates_json": SQUARE, "nrlais_checked_at": "2026-12-07T10:00:00+03:00"},
        {"internal_record_id": "L2", "shape_coordinates_json": '{"type": "Polygon", "coordinates": []}'}]))
    assert change.rows[0]["shape_coordinates_json"] == SQUARE
    assert change.rows[0]["current_land_use"] is None


def test_body_size_limit():
    check_size({"body": {"message": {"payload": message()}}})
    with pytest.raises(InvalidNrlaisMessage, match="larger than"):
        check_size({"body": {"message": {"payload": message()}, "padding": "x" * MAX_MESSAGE_BYTES}})
    with pytest.raises(InvalidNrlaisMessage, match="not JSON"):
        check_size({"body": object()})
