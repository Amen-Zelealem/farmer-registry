"""ISO 8601 text for DateTime columns of intake, history and register rows.

Intake sections are JSON, so a timestamp arrives as text. Core's intake service turns
text into a date for Date columns only (_convert_date_strings_to_objects and
_normalize_model_value); text for a DateTime column reaches asyncpg unchanged and the
write fails ("expected a datetime.date or datetime.datetime instance, got 'str'").
The first such column is the land's nrlais_checked_at, set at intake from
oan-land-api-integration (nrlais/land_data_enrichment.py).

Text that does not parse is left as it is, so the database still reports it.
"""
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime


def datetime_value(value: Any, column: Any) -> Any:
    """The value for one column: ISO text becomes a datetime when the column is a DateTime."""
    if not isinstance(value, str) or column is None or not isinstance(column.type, DateTime):
        return value
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return value
    if not getattr(column.type, "timezone", False) and parsed.tzinfo is not None:
        # timestamp without time zone columns hold naive UTC
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def parse_datetime_strings(data: dict, columns: Any) -> dict:
    """A copy of data with ISO text in DateTime columns parsed. columns: a mapper's columns."""
    out = dict(data)
    for key, value in data.items():
        if isinstance(value, str) and key in columns:
            out[key] = datetime_value(value, columns[key])
    return out
