"""Parse an NRLAIS Partner API payload into change-request rows."""
import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

LAND_SECTION = "farmer_lands"
MAX_ROWS = 50
# A whole signed envelope, serialized. A parcel shape is the only large value.
MAX_MESSAGE_BYTES = 1024 * 1024
MAX_SHAPE_BYTES = 256 * 1024
MAX_TEXT = 100


class InvalidNrlaisMessage(ValueError):
    pass


def _text(name, value):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be text of at most {MAX_TEXT} characters")
    return value


def _land_size(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be a number of at least 0")
    return value


def _timestamp(name, value):
    try:
        datetime.fromisoformat(_text(name, value).replace("Z", "+00:00"))
    except ValueError:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be an ISO 8601 date-time") from None
    return value


def _shape(name, value):
    if isinstance(value, str):
        text = value
    elif isinstance(value, dict):
        text = json.dumps(value, separators=(",", ":"))
    else:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be GeoJSON text or an object")
    if len(text.encode("utf-8")) > MAX_SHAPE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} is larger than {MAX_SHAPE_BYTES} bytes")
    try:
        shape = json.loads(text) if isinstance(value, str) else value
    except ValueError:
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} is not valid JSON") from None
    if not isinstance(shape, dict):
        raise InvalidNrlaisMessage(f"NRLAIS message: {name} must be a GeoJSON object")
    return value


# Each field NRLAIS may change, and its check. None clears a field.
LAND_FIELDS = {
    "land_size": _land_size,
    "unit": _text,
    "current_land_use": _text,
    "shape_type": _text,
    "shape_coordinates_json": _shape,
    "nrlais_status": _text,
    "nrlais_checked_at": _timestamp,
}
SECTIONS = {
    LAND_SECTION: ("farmer_land_tab", LAND_FIELDS),
}


def check_size(envelope: Any) -> None:
    """Refuse an envelope larger than MAX_MESSAGE_BYTES, before any other work on it."""
    try:
        size = len(json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise InvalidNrlaisMessage("NRLAIS message: the body is not JSON") from None
    if size > MAX_MESSAGE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: the body is larger than {MAX_MESSAGE_BYTES} bytes")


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
    if not isinstance(farmer, str) or not farmer or len(farmer) > MAX_TEXT:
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
        if not isinstance(record_id, str) or not record_id or len(record_id) > MAX_TEXT or record_id in seen:
            raise InvalidNrlaisMessage("NRLAIS message: each row needs its own internal_record_id")
        seen.add(record_id)
        if row.get("edit_action", "UPDATE") != "UPDATE":
            raise InvalidNrlaisMessage("NRLAIS message: rows can only UPDATE existing records")
        fields = {key: value for key, value in row.items() if key not in ("internal_record_id", "edit_action")}
        extra = set(fields) - set(allowed)
        if extra:
            raise InvalidNrlaisMessage(f"NRLAIS message: fields not allowed in {section_id}: {sorted(extra)}")
        if not fields:
            raise InvalidNrlaisMessage("NRLAIS message: a row changes nothing")
        for key, value in fields.items():
            if value is not None:
                allowed[key](key, value)
        out.append({"internal_record_id": record_id, "edit_action": "UPDATE", **fields})
    return NrlaisChange(farmer, section_id, tab_id, out)
