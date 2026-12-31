"""Direct NRLAIS parcel lookups (public API V1.2, GET {base}/parcel-data).

look_up() answers in the shape of the land service's POST /v1/lookups, so
land_data_enrichment.py applies both the same way. The values written must stay those of
oan-land-api-integration (its mapping.yaml): both write the same columns.
"""
import logging
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

_logger = logging.getLogger("oan-land-lookup")

# A land id is either one; the API takes exactly one per request.
IDENTIFIERS = ("upid", "adjudication-id")
DATA_DEPTH = "3"  # geometry and rights
# NRLAIS answers 401 to requests closer together than this.
MIN_INTERVAL_SECONDS = 2.0
MAX_LAND_USE = 100  # ingest.py's limit for a text value
# NRLAIS's words for no value.
NO_VALUE = frozenset({"", "none", "null", "undefined", "unknown", "n/a", "na", "-"})

_next_request_at = 0.0


class NrlaisUnavailable(Exception):
    """No definitive answer: timeout, 401, 429, 5xx, or the budget is used up."""


def wait_turn(deadline: float | None = None) -> None:
    """Sleep until this process may call NRLAIS again."""
    wait = _next_request_at - time.monotonic()
    if deadline is not None and time.monotonic() + max(wait, 0) >= deadline:
        raise NrlaisUnavailable("time budget used")
    if wait > 0:
        time.sleep(wait)


def _get_parcel(client: httpx.Client, url: str, identifier: str, land_id: str, deadline: float) -> dict | None:
    """The parcel, or None when NRLAIS says there is none (or more than one)."""
    global _next_request_at
    wait_turn(deadline)
    try:
        response = client.get(url, params={identifier: land_id, "data-depth": DATA_DEPTH},
                              timeout=max(deadline - time.monotonic(), 0.1))
    except httpx.HTTPError as error:
        raise NrlaisUnavailable(f"{type(error).__name__}: {error}") from error
    finally:
        _next_request_at = time.monotonic() + MIN_INTERVAL_SECONDS
    # 400: not a valid id of this kind, or an adjudication id of several parcels.
    if response.status_code in (400, 404):
        return None
    if response.status_code != 200:
        raise NrlaisUnavailable(f"HTTP {response.status_code}")
    try:
        parcel = response.json().get("parcel")
    except (ValueError, AttributeError):
        raise NrlaisUnavailable("the answer is not a JSON object") from None
    if parcel and not isinstance(parcel, dict):
        raise NrlaisUnavailable("the parcel is not a JSON object")
    return parcel or None


def _find_parcel(client, url, land_id, deadline) -> dict | None:
    for identifier in IDENTIFIERS:
        parcel = _get_parcel(client, url, identifier, land_id, deadline)
        if parcel:
            return parcel
    return None


def _geometry(geometry_wkt: str) -> tuple[str, dict]:
    """(shape type, WGS84 GeoJSON) of a WKT polygon in degrees or Adindan UTM 37N metres."""
    from pyproj import Transformer
    from shapely import wkt
    from shapely.geometry import mapping
    from shapely.ops import transform

    def usable(geom):
        return not geom.is_empty and geom.geom_type in ("Polygon", "MultiPolygon")

    try:
        geom = wkt.loads(geometry_wkt)
        if usable(geom) and max(abs(value) for value in geom.bounds) > 180:
            geom = transform(Transformer.from_crs("EPSG:20137", "EPSG:4326", always_xy=True).transform, geom)
        if usable(geom) and not geom.is_valid:
            geom = geom.buffer(0)  # repairs self-touching rings
    except Exception as error:
        raise ValueError(f"unreadable geometry: {error}") from error
    if not usable(geom):
        raise ValueError(f"unusable geometry: {geom.geom_type}")

    def rounded(value):
        return [rounded(item) for item in value] if isinstance(value, (list, tuple)) else round(float(value), 7)

    return geom.geom_type.upper(), {"type": geom.geom_type, "coordinates": rounded(mapping(geom)["coordinates"])}


def _area(value: Any) -> str | None:
    try:
        area = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return format(area.normalize(), "f") if area.is_finite() and area > 0 else None


def _get(value: Any, key: str) -> Any:
    """value[key], ignoring case: NRLAIS spells some keys both ways."""
    if not isinstance(value, Mapping):
        return None
    return next((item for name, item in value.items() if str(name).lower() == key.lower()), None)


def _is_orphan(parcel: Mapping) -> bool | None:
    rights = _get(parcel, "rights")
    first = rights[0] if isinstance(rights, list) and rights else None
    value = str(_get(_get(first, "party"), "isorphan")).strip().lower()
    return {"yes": True, "true": True, "1": True, "y": True,
            "no": False, "false": False, "0": False, "n": False}.get(value)


def _status(status: str) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"nrlais_status": status, "nrlais_checked_at": now}


def land_fields(parcel: Mapping, land_id: str) -> dict:
    """The land's values from a parcel. What NRLAIS does not give is left out, never blanked."""
    fields = _status("valid")
    geometry_wkt = _get(parcel, "geometryWkt")
    if geometry_wkt:
        try:
            fields["shape_type"], fields["shape_coordinates_json"] = _geometry(geometry_wkt)
        except ValueError as error:
            _logger.warning("NRLAIS parcel of land %s: %s", land_id, error)
    area = _area(_get(parcel, "parcelArea"))
    if area:
        fields.update(land_size=area, unit="SQUARE_METER")
    land_use = " ".join(str(_get(parcel, "landUse") or "").split())  # in NRLAIS's own wording, as Gen 1 holds it
    if land_use.lower() not in NO_VALUE:
        fields["current_land_use"] = land_use[:MAX_LAND_USE]
    return fields


def look_up(lands: list[dict], base_url: str, api_key: str, budget_ms: int,
            transport: httpx.BaseTransport | None = None) -> tuple[dict, list[dict]]:
    """(answer, lands NRLAIS gave no answer for).

    The first failure ends the run: the lands after it would most likely fail
    too, each using up the caller's time.
    """
    deadline = time.monotonic() + budget_ms / 1000
    url = base_url.rstrip("/") + "/parcel-data"
    parcels: dict[str, dict | None] = {}
    results: list[dict] = []
    farmer_fields: dict = {}
    with httpx.Client(transport=transport, headers={"api-key": api_key, "Accept": "application/json"}) as client:
        for position, land in enumerate(lands):
            land_id = land["land_id"]
            try:
                if land_id not in parcels:
                    parcels[land_id] = _find_parcel(client, url, land_id, deadline)
                parcel = parcels[land_id]
                fields = land_fields(parcel, land_id) if parcel else _status("invalid")
                orphan = _is_orphan(parcel) if parcel else None
            except Exception as error:  # noqa: BLE001 - any failure goes to the land service
                _logger.warning("direct NRLAIS lookup failed at land %s, %d left to the land service: %s",
                                land_id, len(lands) - position, error)
                return {"results": results, "farmer_fields": farmer_fields}, lands[position:]
            results.append({"land_internal_record_id": land["land_internal_record_id"],
                            "status": "found" if parcel else "not_found", "land_fields": fields})
            if orphan is not None:
                farmer_fields = {"is_orphan": orphan}
    return {"results": results, "farmer_fields": farmer_fields}, []
