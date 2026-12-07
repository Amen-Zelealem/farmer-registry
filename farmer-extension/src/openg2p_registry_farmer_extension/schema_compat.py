"""Existing-database additions owned by OAN's registered migration hook."""

import logging
import re
from pathlib import Path

from sqlalchemy import text

_logger = logging.getLogger("oan-schema-compat")


async def migrate_existing_schema(engine):
    statement = Path(__file__).with_name("native_schema_compat.sql").read_text(encoding="utf-8")
    async with engine.begin() as connection:
        await connection.execute(text(statement))


async def create_land_candidates_view(engine):
    """The read-only view oan-land-api-integration reads (land_candidates.sql).

    Best effort: the land service is optional, so a failure here is logged and
    never stops the registry's own migration.
    """
    try:
        async with engine.begin() as connection:
            for statement in land_candidates_statements():
                await connection.execute(text(statement))
    except Exception:  # noqa: BLE001
        _logger.warning("Could not create oan_land_enrichment_candidates", exc_info=True)


def land_candidates_statements():
    """land_candidates.sql as single statements: asyncpg runs one per call."""
    sql = Path(__file__).with_name("land_candidates.sql").read_text(encoding="utf-8")
    statements = []
    for chunk in re.split(r";[ \t]*\n", sql):
        body = "\n".join(line for line in chunk.splitlines() if not line.lstrip().startswith("--")).strip()
        if body:
            statements.append(body.rstrip(";"))
    return statements
