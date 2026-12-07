"""Checks an NRLAIS message and turns it into change request rows. No I/O.

Only these sections and fields can change, whatever the message says: the
farmer's lands, never the farmer's own record (its latitude / longitude keep the
GPS point collected with the farmer). Each row is an UPDATE of an existing land
of the message's farmer. The section's form is checked again by the
platform when the change request is created.
"""
from dataclasses import dataclass
from typing import Any

SECTIONS = {
    # section id: (tab id, fields NRLAIS may change)
    "farmer_lands": ("farmer_land_tab", frozenset({
        "land_size", "unit", "current_land_use", "shape_type", "shape_coordinates_json",
        "nrlais_status", "nrlais_checked_at"})),
}
LAND_SECTION = "farmer_lands"
MAX_ROWS = 50


class InvalidNrlaisMessage(ValueError):
    pass


@dataclass(frozen=True)
class NrlaisChange:
    farmer_internal_record_id: str
    section_id: str
    tab_id: str
    rows: list[dict[str, Any]]

    @property
    def record_ids(self) -> list[str]:
        return [row["internal_record_id"] for row in self.rows]


def payload_of(envelope: Any) -> Any:
    body = envelope.get("body") if isinstance(envelope, dict) else None
    message = body.get("message") if isinstance(body, dict) else None
    return message.get("payload") if isinstance(message, dict) else None


def parse_change(payload: Any) -> NrlaisChange:
    if not isinstance(payload, dict):
        raise InvalidNrlaisMessage("NRLAIS message: message.payload must be an object")
    farmer = payload.get("farmer_internal_record_id")
    section_id = payload.get("section_id")
    rows = payload.get("rows")
    if not isinstance(farmer, str) or not farmer:
        raise InvalidNrlaisMessage("NRLAIS message: farmer_internal_record_id is required")
    if section_id not in SECTIONS:
        raise InvalidNrlaisMessage(f"NRLAIS message: section {section_id!r} is not one NRLAIS may change")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        raise InvalidNrlaisMessage(f"NRLAIS message: rows must hold 1 to {MAX_ROWS} records")
    tab_id, allowed = SECTIONS[section_id]
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise InvalidNrlaisMessage("NRLAIS message: each row must be an object")
        record_id = row.get("internal_record_id")
        if not isinstance(record_id, str) or not record_id or record_id in seen:
            raise InvalidNrlaisMessage("NRLAIS message: each row needs its own internal_record_id")
        seen.add(record_id)
        if row.get("edit_action", "UPDATE") != "UPDATE":
            raise InvalidNrlaisMessage("NRLAIS message: rows can only UPDATE existing records")
        fields = {key: value for key, value in row.items() if key not in ("internal_record_id", "edit_action")}
        extra = set(fields) - allowed
        if extra:
            raise InvalidNrlaisMessage(f"NRLAIS message: fields not allowed in {section_id}: {sorted(extra)}")
        if not fields:
            raise InvalidNrlaisMessage("NRLAIS message: a row changes nothing")
        if section_id != LAND_SECTION and record_id != farmer:
            raise InvalidNrlaisMessage("NRLAIS message: a location row must be the farmer itself")
        out.append({"internal_record_id": record_id, "edit_action": "UPDATE", **fields})
    return NrlaisChange(farmer, section_id, tab_id, out)
