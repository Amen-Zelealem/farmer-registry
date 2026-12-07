"""NRLAIS land data for a farmer intake, from oan-land-api-integration.

The ODK and Pula enrichers call enrich_lands() once their intake sections exist.
It sends every land that has a land_id to the land service's POST /v1/lookups,
which owns the NRLAIS key, the rate limit, the mapping, the status ledger and
every retry, and merges what comes back into the land and location sections.

It never raises and never retries. A land the service could not finish within
the time budget is left as entered; the service has recorded it and writes it
later through a change request, once the intake is approved. If the service is
down, nothing is lost either: its hourly sweep of the register finds the land.

Contract: oan-land-api-integration docs/openapi.yaml. Rules followed here:
docs/enricher-guide.md. Off unless OAN_LAND_LOOKUP_ENABLED is true.
"""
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
# The only keys the service may set: openapi.yaml LandFields and FarmerFields.
LAND_KEYS = frozenset({"shape_type", "shape_coordinates_json", "land_size", "unit", "current_land_use",
                       "nrlais_status", "nrlais_checked_at"})
# Never latitude / longitude: the farmer keeps the GPS point collected on the form, not the
# NRLAIS parcel centre (decided 2026-12-07).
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
    """The LookupRequest body, or None when no land has a land_id."""
    lands = _land_rows(sections)
    if not lands:
        return None
    if len(lands) > MAX_LANDS:
        # Very rare; the rest have no ledger row, so the sweep takes them after approval.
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
    """Merge a LookupResponse into the sections. Returns how many lands changed."""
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


def enrich_lands(sections: dict, source: str, message_id: str | None = None, *,
                 env: Mapping[str, str] | None = None,
                 transport: httpx.BaseTransport | None = None) -> dict:
    """Add NRLAIS data to the intake's lands in place, and return the sections.

    Never raises: any failure leaves the sections as they were.
    """
    env = os.environ if env is None else env
    if not _enabled(env):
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
            # 400 and 401 are a bug or a wrong key: no retry fixes them, so say so loudly.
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
    """The partner envelope's message id, when the enricher's input carries it."""
    if not isinstance(data, Mapping):
        return None
    for key in ("ingest_message_id", "message_id"):
        if data.get(key):
            return str(data[key])
    header = data.get("header")
    if isinstance(header, Mapping) and header.get("message_id"):
        return str(header["message_id"])
    return None
