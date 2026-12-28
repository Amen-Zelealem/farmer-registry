"""Farmer deduplication schema: names alone stay below the threshold, and
names plus the same or a near birth date reach it with JSON-safe matches.

Mirrors G2PRegisterDomainService in OpenG2P/registry-platform (1.2.2):
- _normalize_match_type, _compute_field_similarity (SequenceMatcher for FUZZY,
  1.0 if exact else 0.8 for DATE_RANGE), _compute_score (default
  similarity_threshold=0.7; missing fields stay in the denominator), and
  _compute_field_matches (raw values stored when either side is falsy).

    pytest farmer-extension/tests/test_farmer_dedup_schema.py
"""

from datetime import date, timedelta
from difflib import SequenceMatcher
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
SCHEMAS_SQL = (
    definitions.META / "register-metadata" / "g2p_register_schemas.sql"
)


def _farmer_schema():
    return definitions.register(FARMER, "g2p_register_schemas")["deduplicate_schema"]


def _threshold():
    return float(definitions.register(FARMER)["dedup_threshold_score"])


def _normalize_match_type(match_type):
    if not match_type:
        return "EXACT"
    normalized = str(match_type).strip().replace("-", "_").upper()
    return {"NUMERIC": "NUMERIC_RANGE", "DATE": "DATE_RANGE"}.get(normalized, normalized)


def _field_similarity(incoming_value, candidate_value, match_type):
    if match_type == "EXACT":
        return 1.0 if str(incoming_value).strip().lower() == str(candidate_value).strip().lower() else 0.0
    if match_type == "FUZZY":
        return SequenceMatcher(
            None,
            str(incoming_value).strip().lower(),
            str(candidate_value).strip().lower(),
        ).ratio()
    if match_type == "DATE_RANGE":
        return 1.0 if str(incoming_value).strip() == str(candidate_value).strip() else 0.8
    return 0.0


def _score(schema, incoming, candidate):
    total_weighted = 0.0
    total_weight = 0.0
    for field in schema:
        name = field["field_name"]
        match_type = _normalize_match_type(field.get("match_type"))
        weight = field.get("weight", 1.0)
        sim_threshold = field.get("similarity_threshold", 0.7)
        total_weight += weight
        x, y = incoming.get(name), getattr(candidate, name, None)
        if not x or not y:
            continue
        sim = _field_similarity(x, y, match_type)
        if sim >= sim_threshold:
            total_weighted += sim * weight
    return 0.0 if total_weight == 0 else (total_weighted / total_weight) * 100


def _field_matches(schema, incoming, candidate):
    matches = {}
    for field in schema:
        name = field["field_name"]
        match_type = _normalize_match_type(field.get("match_type"))
        x, y = incoming.get(name), getattr(candidate, name, None)
        if not x or not y:
            matches[name] = {"incoming": x, "candidate": y, "similarity": 0.0, "match_type": match_type}
            continue
        matches[name] = {
            "incoming": str(x),
            "candidate": str(y),
            "similarity": _field_similarity(x, y, match_type),
            "match_type": match_type,
        }
    return matches


def test_farmer_dedup_seed_matches_expected_weights_and_upsert():
    row = definitions.register(FARMER)
    assert row["dedup_is_enabled"] == "TRUE"
    assert float(row["dedup_threshold_score"]) == 70

    schema = _farmer_schema()
    by_name = {entry["field_name"]: entry for entry in schema}
    assert set(by_name) == {"first_name", "middle_name", "last_name", "birth_date"}

    assert by_name["first_name"] == {"weight": 0.3, "field_name": "first_name", "match_type": "fuzzy"}
    assert by_name["middle_name"] == {"weight": 0.1, "field_name": "middle_name", "match_type": "fuzzy"}
    assert by_name["last_name"] == {"weight": 0.2, "field_name": "last_name", "match_type": "fuzzy"}
    assert by_name["birth_date"] == {
        "weight": 0.4,
        "field_name": "birth_date",
        "match_type": "date_range",
        "range_days": 7,
    }

    assert abs(sum(f["weight"] for f in schema) - 1.0) < 1e-9
    assert abs(sum(f["weight"] for f in schema if f["field_name"] != "birth_date") - 0.6) < 1e-9

    sql = SCHEMAS_SQL.read_text(encoding="utf-8")
    assert 'ON CONFLICT ("register_id") DO UPDATE SET "deduplicate_schema" = EXCLUDED."deduplicate_schema"' in sql


def test_names_only_stay_below_threshold():
    schema = _farmer_schema()
    threshold = _threshold()
    names = {"first_name": "Abebe", "middle_name": "Kebede", "last_name": "Bekele"}

    cases = [
        ({**names, "birth_date": None}, SimpleNamespace(**names, birth_date=date(1990, 5, 12))),
        ({**names, "birth_date": date(1990, 5, 12)}, SimpleNamespace(**names, birth_date=None)),
        ({**names, "birth_date": None}, SimpleNamespace(**names, birth_date=None)),
    ]
    for incoming, candidate in cases:
        score = _score(schema, incoming, candidate)
        assert score == pytest.approx(60.0)
        assert score < threshold


def test_names_with_same_birth_date_reach_threshold_and_serialize():
    schema = _farmer_schema()
    threshold = _threshold()
    dob = date(1990, 5, 12)
    incoming = {"first_name": "Abebe", "middle_name": "Kebede", "last_name": "Bekele", "birth_date": dob}
    candidate = SimpleNamespace(**incoming)

    score = _score(schema, incoming, candidate)
    assert score == 100.0
    assert score >= threshold

    matches = _field_matches(schema, incoming, candidate)
    payload = json.loads(json.dumps(matches))
    assert payload["birth_date"] == {
        "incoming": "1990-05-12",
        "candidate": "1990-05-12",
        "similarity": 1.0,
        "match_type": "DATE_RANGE",
    }


def test_names_with_near_birth_date_reach_threshold_and_serialize():
    schema = _farmer_schema()
    threshold = _threshold()
    range_days = next(f["range_days"] for f in schema if f["field_name"] == "birth_date")
    dob = date(1990, 5, 12)
    near_dob = dob + timedelta(days=range_days)
    incoming = {"first_name": "Abebe", "middle_name": "Kebede", "last_name": "Bekele", "birth_date": dob}
    candidate = SimpleNamespace(first_name="Abebe", middle_name="Kebede", last_name="Bekele", birth_date=near_dob)

    score = _score(schema, incoming, candidate)
    assert score == pytest.approx(92.0)
    assert score >= threshold

    matches = _field_matches(schema, incoming, candidate)
    payload = json.loads(json.dumps(matches))
    assert payload["birth_date"] == {
        "incoming": "1990-05-12",
        "candidate": near_dob.isoformat(),
        "similarity": 0.8,
        "match_type": "DATE_RANGE",
    }
