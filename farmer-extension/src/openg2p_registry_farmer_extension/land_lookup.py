"""Optional NRLAIS land enrichment for ODK/Pula intakes.

1. Ask NRLAIS directly (nrlais_client.py), when OAN_NRLAIS_BASE_URL and
   OAN_NRLAIS_API_KEY are set.
2. Send the lands it gave no answer for to the land service, POST /v1/lookups.

Off unless OAN_LAND_LOOKUP_ENABLED is true. Never raises; lands still pending
stay as entered and the land service writes them later.

Both calls block: each takes up to the budget (at most MAX_BUDGET_MS), and the
second 2 s more. They run in the payload enrichers, which the Celery worker's
ingest_data_transformation_worker calls synchronously with a sync Session,
outside any event loop. If this is ever called on a running event loop it does
not call out, so it cannot stall one.

A land's NRLAIS result (NRLAIS_RESULT) is written by the registry's NRLAIS code alone: this
lookup, NRLAIS's signed messages, the Lands table's Validate and land_recheck.py
(NrlaisIngestService.save_change). Anything else that saves a land has it taken out
(without_nrlais_result): a partner's rows (g2p_farmer_enricher_services._rows), a staff or
file-import save of a form's land (G2PFarmerIntakeFormDataService) and a change request not made
inside written_by_nrlais() (nrlais_ingest.install_result_guard). A land given another Land ID
loses its result, as it was another parcel's: on a form when saved
(g2p_intake_form_data_service_farmer.without_stale_nrlais), in the register at approval
(stale_in_register).
"""
import asyncio
import contextvars
import json
import logging
import os
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from . import nrlais_client

_logger = logging.getLogger("oan-land-lookup")

LANDS = "farmer_lands"
LOCATION = "farmer_location"
IDENTITY = "farmer_identity"
MAX_LANDS = 20
DEFAULT_BUDGET_MS = 8000
MAX_BUDGET_MS = 15000
LAND_KEYS = frozenset({"shape_type", "shape_coordinates_json", "land_size", "unit", "current_land_use",
                       "nrlais_status", "nrlais_checked_at"})
# Keep form GPS; do not overwrite with the NRLAIS parcel centre.
FARMER_KEYS = frozenset({"is_orphan"})
APPLY_STATUSES = ("found", "not_found")


def _enabled(env: Mapping[str, str]) -> bool:
    return str(env.get("OAN_LAND_LOOKUP_ENABLED", "")).strip().lower() in ("1", "true", "yes")


def _budget(env: Mapping[str, str]) -> int:
    try:
        value = int(env.get("OAN_LAND_LOOKUP_BUDGET_MS") or DEFAULT_BUDGET_MS)
    except ValueError:
        value = DEFAULT_BUDGET_MS
    return max(1000, min(value, MAX_BUDGET_MS))


def _land_rows(sections: Mapping[str, Any]) -> list[dict]:
    rows = sections.get(LANDS) or []
    return [row for row in rows if isinstance(row, dict) and row.get("internal_record_id")
            and str(row.get("land_id") or "").strip()]


def _farmer_ref(sections: Mapping[str, Any]) -> dict[str, str | None]:
    identity = (sections.get(IDENTITY) or [{}])[0] or {}
    farmer_id = identity.get("odk_farmer_id") or identity.get("pula_id")
    woreda = None
    location = (sections.get(LOCATION) or [{}])[0] or {}
    hierarchy = location.get("geo_code_hierarchy_json")
    try:
        if isinstance(hierarchy, str):
            hierarchy = json.loads(hierarchy)
        for level in (hierarchy or {}).get("hierarchy") or []:
            if str(level.get("level_mnemonic") or "").upper() == "WOREDA":
                woreda = str(level.get("level_value_id") or "") or None
    except (ValueError, AttributeError, TypeError):
        woreda = None
    return {"source_farmer_id": str(farmer_id)[:100] if farmer_id else None,
            "woreda_code": woreda[:50] if woreda else None}


def build_request(sections: Mapping[str, Any], source: str, message_id: str | None,
                  budget_ms: int) -> dict | None:
    lands = _land_rows(sections)
    if not lands:
        return None
    if len(lands) > MAX_LANDS:
        _logger.warning("land lookup: %d lands on one intake, sending the first %d", len(lands), MAX_LANDS)
    return {
        "source": source,
        "ingest_message_id": str(message_id)[:200] if message_id else None,
        "farmer": _farmer_ref(sections),
        "budget_ms": budget_ms,
        "lands": [{"land_internal_record_id": str(row["internal_record_id"]),
                   "land_id": str(row["land_id"]).strip()} for row in lands[:MAX_LANDS]],
    }


def apply_response(sections: dict, answer: Mapping[str, Any]) -> int:
    by_id = {str(row["internal_record_id"]): row for row in _land_rows(sections)}
    changed = 0
    for result in answer.get("results") or []:
        row = by_id.get(str(result.get("land_internal_record_id")))
        if row is None or result.get("status") not in APPLY_STATUSES:
            continue
        fields = {k: v for k, v in (result.get("land_fields") or {}).items() if k in LAND_KEYS}
        if fields:
            row.update(fields)
            changed += 1
    farmer = {k: v for k, v in (answer.get("farmer_fields") or {}).items() if k in FARMER_KEYS}
    if farmer:
        location = sections.get(LOCATION)
        if not isinstance(location, list):
            location = sections[LOCATION] = []
        if not location:
            location.append({})
        location[0].update(farmer)
    return changed


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _enrich_from_nrlais(sections: dict, body: dict, env: Mapping[str, str],
                        transport: httpx.BaseTransport | None) -> list[dict]:
    """Merge NRLAIS's own answers. Returns the lands it gave no answer for."""
    url = str(env.get("OAN_NRLAIS_BASE_URL") or "")
    key = str(env.get("OAN_NRLAIS_API_KEY") or "")
    if not url or not key:
        return body["lands"]
    answer, failed = nrlais_client.look_up(body["lands"], url, key, body["budget_ms"], transport)
    changed = apply_response(sections, answer)
    _logger.info("direct NRLAIS lookup for message %s: %d of %d lands answered", body["ingest_message_id"],
                 changed, len(body["lands"]))
    if failed:
        nrlais_client.wait_turn()  # the land service calls the same NRLAIS next
    return failed


def _enrich_from_land_service(sections: dict, body: dict, env: Mapping[str, str],
                              transport: httpx.BaseTransport | None) -> None:
    message_id = body["ingest_message_id"]
    url = str(env.get("OAN_LAND_LOOKUP_URL") or "").rstrip("/")
    key = str(env.get("OAN_LAND_LOOKUP_API_KEY") or "")
    if not url or not key:
        _logger.error("land lookup is enabled but OAN_LAND_LOOKUP_URL or OAN_LAND_LOOKUP_API_KEY is unset")
        return
    with httpx.Client(timeout=(body["budget_ms"] + 2000) / 1000, transport=transport) as client:
        response = client.post(url + "/v1/lookups", json=body, headers={"X-API-Key": key})
    if response.status_code != 200:
        level = logging.ERROR if response.status_code in (400, 401) else logging.WARNING
        _logger.log(level, "land lookup for message %s: HTTP %s %s", message_id,
                    response.status_code, response.text[:300])
        return
    changed = apply_response(sections, response.json())
    _logger.info("land lookup for message %s: %d of %d lands enriched", message_id, changed,
                 len(body["lands"]))


def enrich_lands(sections: dict, source: str, message_id: str | None = None, *,
                 env: Mapping[str, str] | None = None,
                 transport: httpx.BaseTransport | None = None) -> dict:
    """Merge NRLAIS land data into intake sections. Never raises."""
    env = os.environ if env is None else env
    if not _enabled(env):
        return sections
    if _on_event_loop():
        _logger.error("land lookup for message %s skipped: called on a running event loop", message_id)
        return sections
    try:
        body = build_request(sections, source, message_id, _budget(env))
        if body is None:
            return sections
        body["lands"] = _enrich_from_nrlais(sections, body, env, transport)
        if body["lands"]:
            _enrich_from_land_service(sections, body, env, transport)
    except Exception:  # noqa: BLE001 - never fail an intake over land data
        _logger.warning("land lookup skipped for message %s", message_id, exc_info=True)
    return sections


def message_id_of(data: Any) -> str | None:
    if not isinstance(data, Mapping):
        return None
    for key in ("ingest_message_id", "message_id"):
        if data.get(key):
            return str(data[key])
    header = data.get("header")
    if isinstance(header, Mapping) and header.get("message_id"):
        return str(header["message_id"])
    return None


@dataclass(frozen=True)
class Land:
    """A land to look up, as oan_land_enrichment_candidates lists it (land_candidates.sql)."""

    internal_record_id: str
    farmer_internal_record_id: str
    land_id: str
    farmer_id: str | None
    geo_hierarchy: object


def look_up(land: Land, env=None, message_id: str | None = None) -> dict | None:
    """The land's NRLAIS values, or None when neither NRLAIS nor the land service answered.
    Used by the Lands table's Validate (land_validate.py) and the worker's land_recheck.py.
    Blocks: run it off the event loop."""
    sections = {
        "farmer_identity": [{"odk_farmer_id": land.farmer_id}],
        "farmer_location": [{"geo_code_hierarchy_json": land.geo_hierarchy}],
        LANDS: [{"internal_record_id": land.internal_record_id, "land_id": land.land_id}],
    }
    # The land service takes the sources it knows; this is a staff request about any land.
    enrich_lands(sections, "ODK", message_id or f"validate:{land.internal_record_id}", env=env)
    row = sections[LANDS][0]
    if not row.get("nrlais_status"):
        return None
    fields = {key: row[key] for key in LAND_KEYS if key in row}
    if "land_size" in fields:
        size = float(fields["land_size"])  # the Partner API change takes a number
        fields["land_size"] = int(size) if size.is_integer() else size
    return fields


# --- Who writes a land's NRLAIS result ---------------------------------------------------------

NRLAIS_RESULT = ("nrlais_status", "nrlais_checked_at", "shape_type", "shape_coordinates_json")

_by_nrlais = contextvars.ContextVar("oan_nrlais_result_writer", default=False)


@contextmanager
def written_by_nrlais():
    """Change requests created inside this block keep the NRLAIS result their rows carry."""
    token = _by_nrlais.set(True)
    try:
        yield
    finally:
        _by_nrlais.reset(token)


def nrlais_result_trusted() -> bool:
    return _by_nrlais.get()


def without_nrlais_result(record: dict) -> dict:
    """record without the NRLAIS result; the same dict when it has none."""
    if not any(key in record for key in NRLAIS_RESULT):
        return record
    return {key: value for key, value in record.items() if key not in NRLAIS_RESULT}


def cleared_nrlais_result(record: dict) -> dict:
    """record with the NRLAIS result emptied."""
    return {**record, **dict.fromkeys(NRLAIS_RESULT)}


def land_id_changed(before, after) -> bool:
    return str(before or "").strip() != str(after or "").strip()


def strip_nrlais_result(payload) -> None:
    """Take the NRLAIS result out of a change request's rows, in place."""
    for row in payload.change_payload or []:
        extra = getattr(row, "__pydantic_extra__", None)
        if extra:
            for key in NRLAIS_RESULT:
                extra.pop(key, None)


async def stale_in_register(rows: list[dict], session) -> bool:
    """Empty, in place, the NRLAIS result of each UPDATE row giving a land of the register
    another Land ID. True when a row changed. NRLAIS's own changes never carry land_id."""
    from .register_domain.models import G2PRegisterLand

    changed = False
    for row in rows:
        if row.get("edit_action") != "UPDATE" or "land_id" not in row or not row.get("internal_record_id"):
            continue
        land = await session.get(G2PRegisterLand, row["internal_record_id"])
        if land is None or not land_id_changed(land.land_id, row["land_id"]):
            continue
        if not land.nrlais_status and not any(row.get(key) for key in NRLAIS_RESULT):
            continue
        row.update(dict.fromkeys(NRLAIS_RESULT))
        changed = True
    return changed
