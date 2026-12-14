"""The seeded definitions (meta_data/register-metadata and registry_languages.sql), read
from the SQL so tests can check them without a database."""
import json
import re
from functools import cache
from pathlib import Path

META = Path(__file__).resolve().parents[1] / "src/openg2p_registry_farmer_extension/meta_data"
JSON_COLUMNS = {"section_ui_schema", "deduplicate_schema", "search_result_schema", "filter_schema",
                "core_translation", "domain_translation"}
_VALUE = re.compile(r"\s*('(?:[^']|'')*'|[^,()']+)\s*([,)])", re.S)


@cache
def _rows(name: str) -> tuple:
    folder = "registry-configurations" if name == "registry_languages" else "register-metadata"
    sql = (META / folder / f"{name}.sql").read_text(encoding="utf-8")
    head = re.search(r"INSERT INTO [^(]*\(([^)]*)\) VALUES\n", sql)
    columns = [column.strip().strip('"') for column in head.group(1).split(",")]
    rows, at = [], head.end()
    while at < len(sql) and sql[at] == "(":
        at, values = at + 1, []
        while True:
            found = _VALUE.match(sql, at)
            text, end, at = found.group(1).strip(), found.group(2), found.end()
            if text.startswith("'"):
                text = text[1:-1].replace("''", "'")
            values.append(None if found.group(1).strip() == "NULL" else text)
            if end == ")":
                break
        rows.append(dict(zip(columns, values, strict=True)))
        at += len(",\n") if sql.startswith(",\n", at) else 0
    return tuple(rows)


def rows(name: str) -> list[dict]:
    """The rows of one definition table, JSON columns parsed (a fresh copy each call)."""
    return [{key: json.loads(value) if key in JSON_COLUMNS and value else value for key, value in row.items()}
            for row in _rows(name)]


def sections() -> dict[str, dict]:
    return {row["section_id"]: row for row in rows("g2p_register_sections")}


def section(section_id: str) -> dict:
    return sections()[section_id]


def register(register_id: str, table: str = "g2p_register_definitions") -> dict:
    return next(row for row in rows(table) if row["register_id"] == register_id)


def translations() -> dict[str, str]:
    return next(row for row in rows("registry_languages") if row["language_code"] == "en")["domain_translation"]


def attached(tab_id: str, table: str = "g2p_intake_form_ui_tab_sections") -> list[str]:
    """The section ids of a tab, in the order shown."""
    found = [row for row in rows(table) if row["tab_id"] == tab_id]
    return [row["section_id"] for row in sorted(found, key=lambda row: int(row["section_order"]))]


def widgets(node):
    """Every widget and table column under a section schema."""
    if isinstance(node, dict):
        if "widget-id" in node or "column-key" in node:
            yield node
        node = node.values()
    if not isinstance(node, (str, int, float, type(None))):
        for item in node:
            yield from widgets(item)
