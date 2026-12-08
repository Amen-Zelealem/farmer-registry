"""Optional NRLAIS land enrichment for ODK/Pula intakes via POST /v1/lookups.

Off unless OAN_LAND_LOOKUP_ENABLED is true. Never raises or retries; pending
lands stay as entered and the land service writes them later.

The call is blocking (at most MAX_BUDGET_MS + 2 s). It runs in the payload
enrichers, which the Celery worker's ingest_data_transformation_worker calls
synchronously with a sync Session, outside any event loop. If it is ever
called on a running event loop it does not call out, so it cannot stall one.
"""
import asyncio
import json
import logging
import os
from collections.abc import Mapping
from typing import Any

import httpx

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


def enrich_lands(sections: dict, source: str, message_id: str | None = None, *,
                 env: Mapping[str, str] | None = None,
                 transport: httpx.BaseTransport | None = None) -> dict:
    """Merge NRLAIS lookup results into intake sections. Never raises."""
    env = os.environ if env is None else env
    if not _enabled(env):
        return sections
    if _on_event_loop():
        _logger.error("land lookup for message %s skipped: called on a running event loop", message_id)
        return sections
    try:
        budget = _budget(env)
        body = build_request(sections, source, message_id, budget)
        if body is None:
            return sections
        url = str(env.get("OAN_LAND_LOOKUP_URL") or "").rstrip("/")
        key = str(env.get("OAN_LAND_LOOKUP_API_KEY") or "")
        if not url or not key:
            _logger.error("land lookup is enabled but OAN_LAND_LOOKUP_URL or OAN_LAND_LOOKUP_API_KEY is unset")
            return sections
        with httpx.Client(timeout=(budget + 2000) / 1000, transport=transport) as client:
            response = client.post(url + "/v1/lookups", json=body, headers={"X-API-Key": key})
        if response.status_code != 200:
            level = logging.ERROR if response.status_code in (400, 401) else logging.WARNING
            _logger.log(level, "land lookup for message %s: HTTP %s %s", message_id,
                        response.status_code, response.text[:300])
            return sections
        changed = apply_response(sections, response.json())
        _logger.info("land lookup for message %s: %d of %d lands enriched", message_id, changed,
                     len(body["lands"]))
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
