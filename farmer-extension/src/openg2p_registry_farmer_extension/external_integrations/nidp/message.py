"""The dedup service's Fayda result for an approved farmer: checks and routing, no platform code.

ingest.py receives the signed message; this module says what it may hold
and where each value goes:

* profile values (names, gender, birth date, IDs, the photo) become change
  requests, one per section, in the section where the field is an editable
  widget, so they go through approval like any edit;
* the Fayda status fields (fayda_validated, fayda_response, *_status, ...) are
  read-only on every section and set only by a Fayda check, so they are written
  on the farmer directly, as the arrival check (fayda_data_enrichment.py) writes them.

The rules match fayda_data_enrichment.py and the service's gen2/mapping.py.
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

MAX_TEXT = 200
MAX_PHOTO_BYTES = 200 * 1024  # base64 of the service's 100 kB JPEG, with room
ID_COLUMNS = ("foundational_id", "fin", "rid")
ID_LENGTHS = {"foundational_id": 16, "fin": 12, "rid": 29}
VERDICTS = frozenset({"verified", "invalid", "incomplete", "pending", "duplicate", "bad_format"})
NAME_FIELDS = ("first_name", "middle_name", "last_name",
               "first_name_local", "middle_name_local", "last_name_local",
               "first_name_amharic", "father_name_amharic", "grandfather_name_amharic")
PROFILE_FIELDS = frozenset({*NAME_FIELDS, "local_name_from_fayda", "gender", "birth_date",
                            "foundational_id", "fin", "has_national_id"})
STATUS_FIELDS = frozenset({"fayda_validated", "fayda_response",
                           "foundational_id_status", "foundational_id_description", "foundational_id_expiry_date",
                           "fin_status", "fin_description", "fin_validated", "fin_response",
                           "rid_status", "rid_description", "rid_validated", "rid_response",
                           "enrichment_status", "enrichment_remark"})
BOOLEANS = frozenset({"fayda_validated", "fin_validated", "rid_validated", "has_national_id", "local_name_from_fayda"})
DATES = frozenset({"birth_date", "foundational_id_expiry_date"})
PHOTO_FIELD = "record_image_document_id"
# Worked out from the old birth date; cleared with a new one where the section lets them be edited.
CLEARED_WITH_BIRTH_DATE = ("birth_date_ec", "estimated_age")
FARMER_REGISTER_ID = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
# The register's own sections, each with its first tab: what route() takes.
SECTIONS_SQL = """
    SELECT s.section_id, ts.tab_id, s.section_ui_schema
      FROM g2p_register_sections s
      LEFT JOIN LATERAL (SELECT tab_id FROM g2p_register_ui_tab_sections t
                          WHERE t.section_id = s.section_id ORDER BY tab_id LIMIT 1) ts ON TRUE
     WHERE s.register_id = :register AND s.section_register_id = :register
     ORDER BY s.section_id
"""
# The columns a table has, so that a write names no other.
COLUMNS_SQL = """
    SELECT column_name FROM information_schema.columns
     WHERE table_schema = current_schema() AND table_name = :table
"""


class InvalidNidpMessage(ValueError):
    """A message this module refuses; the text says why."""


def compact(value: Any) -> str:
    """The value as text without spaces."""
    return "".join(str(value or "").split())


@dataclass(frozen=True)
class FaydaResult:
    """A checked message: the farmer, the ID that was checked, the verdict and what to write."""

    internal_record_id: str
    checked_id: str
    checked_id_column: str
    verdict: str
    profile: dict[str, Any]
    status: dict[str, Any]
    photo: dict[str, str] | None


def payload_of(envelope: Any) -> Any:
    """The envelope's body.message.payload."""
    try:
        return envelope["body"]["message"]["payload"]
    except (KeyError, TypeError):
        raise InvalidNidpMessage("NIDP message: send the result in message.payload") from None


def _text(name: str, value: Any) -> str:
    """The value, which must be text of at most MAX_TEXT characters."""
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise InvalidNidpMessage(f"NIDP message: {name} must be text of at most {MAX_TEXT} characters")
    return value


def _value(name: str, value: Any) -> Any:
    """The value, which must be what the field takes: a boolean, a date, a gender, an ID or text."""
    if value is None:
        return None
    if name in BOOLEANS:
        if not isinstance(value, bool):
            raise InvalidNidpMessage(f"NIDP message: {name} must be true or false")
        return value
    if name in DATES:
        try:
            date.fromisoformat(_text(name, value))
        except ValueError:
            raise InvalidNidpMessage(f"NIDP message: {name} must be a YYYY-MM-DD date") from None
        return value
    if name == "gender" and value not in ("Male", "Female"):
        raise InvalidNidpMessage("NIDP message: gender must be Male or Female")
    if name in ID_LENGTHS and not re.fullmatch(rf"[0-9]{{{ID_LENGTHS[name]}}}", _text(name, value)):
        raise InvalidNidpMessage(f"NIDP message: {name} must be {ID_LENGTHS[name]} digits")
    return _text(name, value)


def parse_result(payload: Any) -> FaydaResult:
    """The payload as a FaydaResult. InvalidNidpMessage for anything a result may not hold."""
    if not isinstance(payload, dict):
        raise InvalidNidpMessage("NIDP message: the payload must be an object")
    record = payload.get("internal_record_id")
    column = payload.get("checked_id_column")
    checked = payload.get("checked_id")
    verdict = payload.get("verdict")
    values = payload.get("values")
    photo = payload.get("photo")
    if not isinstance(record, str) or not record or len(record) > 100:
        raise InvalidNidpMessage("NIDP message: internal_record_id is required")
    if column not in ID_COLUMNS:
        raise InvalidNidpMessage("NIDP message: checked_id_column must be foundational_id, fin or rid")
    if not isinstance(checked, str) or not checked or len(checked) > 64:
        raise InvalidNidpMessage("NIDP message: checked_id is required")
    if verdict not in VERDICTS:
        raise InvalidNidpMessage(f"NIDP message: unknown verdict {verdict!r}")
    if not isinstance(values, dict) or not values:
        raise InvalidNidpMessage("NIDP message: values must be a non-empty object")
    extra = set(values) - PROFILE_FIELDS - STATUS_FIELDS
    if extra:
        raise InvalidNidpMessage(f"NIDP message: fields not allowed: {sorted(extra)}")
    clean = {key: _value(key, value) for key, value in values.items()}
    profile = {key: value for key, value in clean.items() if key in PROFILE_FIELDS}
    if profile and verdict != "verified":
        raise InvalidNidpMessage("NIDP message: profile values come only with a verified result")
    if photo is not None:
        if verdict != "verified" or not isinstance(photo, dict) or not isinstance(photo.get("data"), str):
            raise InvalidNidpMessage("NIDP message: photo must be an object with data, only when verified")
        if len(photo["data"]) > MAX_PHOTO_BYTES:
            raise InvalidNidpMessage(f"NIDP message: photo is larger than {MAX_PHOTO_BYTES} bytes")
        photo = {"name": _text("photo.name", photo.get("name") or "fayda_photo.jpg"),
                 "type": _text("photo.type", photo.get("type") or "image/jpeg"), "data": photo["data"]}
    status = {key: value for key, value in clean.items() if key in STATUS_FIELDS}
    if column in ("fin", "rid"):  # the FIN's or RID's own result, as fayda_data_enrichment.py writes it
        status.update({f"{column}_{key[6:]}": status[key] for key in ("fayda_validated", "fayda_response") if key in status})
    return FaydaResult(record, compact(checked), column, verdict, profile, status, photo)


def editable_fields(schema: Any, register_id: str) -> set[str]:
    """The register's own fields a section lets people edit (not tables, not read-only)."""
    if not isinstance(schema, dict) or schema.get("section-editable") is False:
        return set()
    prefix, found = register_id + ".", set()

    def walk(node):
        if isinstance(node, dict):
            path = node.get("widget-data-path")
            if (isinstance(path, str) and path.startswith(prefix) and node.get("widget-type") != "table"
                    and not node.get("widget-readonly")):
                found.add(path[len(prefix):])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(schema.get("panels"))
    return found


@dataclass(frozen=True)
class SectionChange:
    """The values one section takes, and the tab it is on."""

    section_id: str
    tab_id: str
    values: dict[str, Any]


def route(values: dict[str, Any], sections: list[tuple[str, str, Any]], register_id: str,
          current: dict[str, Any]) -> tuple[list[SectionChange], list[str]]:
    """Group the changed values by the first section (with a tab) that can edit each.

    sections: (section_id, tab_id, section_ui_schema) of the register's own sections.
    current: the farmer's row. Returns the changes and the fields no section can edit.
    """
    changed = {key: value for key, value in values.items() if str(current.get(key) or "") != str(value or "")}
    homes = [(sid, tab, editable_fields(schema, register_id)) for sid, tab, schema in sections if tab]
    grouped: dict[str, dict[str, Any]] = {}
    unplaced = []
    for key, value in changed.items():
        home = next((h for h in homes if key in h[2]), None)
        if home is None:
            unplaced.append(key)
            continue
        grouped.setdefault(home[0], {})[key] = value
    tabs = {sid: tab for sid, tab, _ in homes}
    editable = {sid: fields for sid, _, fields in homes}
    for sid, fields in grouped.items():
        if "birth_date" in fields:
            fields.update({key: None for key in CLEARED_WITH_BIRTH_DATE
                           if key in editable[sid] and current.get(key) is not None})
    changes = [SectionChange(sid, tabs[sid], fields) for sid, fields in sorted(grouped.items())]
    return changes, sorted(unplaced)
