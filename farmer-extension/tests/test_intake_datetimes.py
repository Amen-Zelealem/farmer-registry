"""ISO text for DateTime columns at intake (register_domain/services/intake_datetimes.py).

Loaded by path: the services package imports the registry platform, this module does not.
"""
import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import Column, Date, DateTime, Integer, MetaData, String, Table

PATH = (Path(__file__).resolve().parents[1] / "src/openg2p_registry_farmer_extension"
        / "register_domain/services/intake_datetimes.py")
spec = importlib.util.spec_from_file_location("intake_datetimes", PATH)
dt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dt)

# A plain table, not an ORM class: a mapper declared here would make a later
# configure_mappers() rerun the platform's mapper hooks for the whole suite.
COLUMNS = Table(
    "land", MetaData(),
    Column("id", Integer, primary_key=True),
    Column("nrlais_checked_at", DateTime(timezone=True)),
    Column("created_at", DateTime),
    Column("planted", Date),
    Column("land_id", String),
).c


def test_nrlais_checked_at_text_becomes_an_aware_datetime():
    out = dt.parse_datetime_strings({"nrlais_checked_at": "2026-12-07T07:48:08Z"}, COLUMNS)
    assert out["nrlais_checked_at"] == datetime(2026, 12, 7, 7, 48, 8, tzinfo=UTC)


def test_naive_column_gets_naive_utc():
    out = dt.parse_datetime_strings({"created_at": "2026-12-07T10:48:08+03:00"}, COLUMNS)
    assert out["created_at"] == datetime(2026, 12, 7, 7, 48, 8)


def test_other_columns_and_values_are_untouched():
    data = {"land_id": "2026-12-07T07:48:08Z", "planted": "2026-12-07", "unknown": "2026-12-07T07:48:08Z",
            "created_at": datetime(2026, 1, 1), "nrlais_checked_at": None}
    assert dt.parse_datetime_strings(data, COLUMNS) == data


def test_blank_is_none_and_bad_text_is_left_for_the_database_to_report():
    assert dt.datetime_value("  ", COLUMNS["nrlais_checked_at"]) is None
    assert dt.datetime_value("yesterday", COLUMNS["nrlais_checked_at"]) == "yesterday"
    assert dt.datetime_value("2026-12-07", COLUMNS["nrlais_checked_at"]) == datetime(2026, 12, 7)
    assert dt.datetime_value(date(2026, 12, 7), COLUMNS["nrlais_checked_at"]) == date(2026, 12, 7)
