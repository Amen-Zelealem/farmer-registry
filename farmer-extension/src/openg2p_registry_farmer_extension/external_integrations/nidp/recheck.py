"""Worker task: ask NIDP again for farmers whose Fayda ID changed (ID_CHANGED, 67_fayda_id_changed.sql) and
for intakes whose ID was never checked. A draft takes the status only (draft_status_only), a submitted
intake the details too, an approved farmer the status; new approved details are left to the dedup
service (ingest.py). Off unless OAN_NIDP_LOOKUP_ENABLED is true."""
import asyncio
import logging
import os
import sys
import time
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any

_logger = logging.getLogger(__name__)

TASK_NAME = "farmer_fayda_recheck_worker"
SCHEDULE_KEY = "farmer_fayda_recheck_beat_producer"
SCHEDULE_SECONDS = 30
BATCH_SIZE = 20
ID_CHANGED = "ID_CHANGED"
# A verified draft's remark: its details are written once it is submitted (plan, PENDING_SQL).
DRAFT_REMARK = "Fayda: verified on the draft; the details are added when it is submitted"
# An intake's row is due when its ID changed, or when it has an ID that was never checked.
PENDING_DUE = """(f.fayda_response = 'ID_CHANGED' OR (f.fayda_response IS NULL AND COALESCE(
        NULLIF(REPLACE(f.foundational_id, ' ', ''), ''), NULLIF(REPLACE(f.fin, ' ', ''), ''),
        NULLIF(REPLACE(f.rid, ' ', ''), '')) IS NOT NULL))"""
# ... or, once submitted, when it was verified as a draft and its details wait (DRAFT_REMARK).
SUBMITTED_DUE = "(s.draft_status = 'FINAL' AND f.enrichment_remark = :draft_remark)"
ACTOR = "Fayda recheck"

PENDING_SQL = """
    SELECT f.*, s.submission_id::text AS oan_submission_id, s.draft_status AS oan_draft_status
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE (""" + PENDING_DUE + " OR " + SUBMITTED_DUE + """) AND s.approval_status = 'PENDING'
     ORDER BY s.draft_status = 'FINAL' DESC
     LIMIT :limit
"""
REGISTERED_SQL = """
    SELECT f.* FROM g2p_register_farmers f
     WHERE f.fayda_response = 'ID_CHANGED' AND COALESCE(f.record_status, '') <> 'ARCHIVED'
     LIMIT :limit
"""
TABLES = {"pending": "g2p_intake_form_farmers", "registered": "g2p_register_farmers"}
DATE_FIELDS = ("birth_date", "foundational_id_expiry_date")


def _enrichment():
    """fayda_data_enrichment.py, imported when first needed (tests set their own)."""
    from openg2p_registry_farmer_extension.external_integrations.nidp import fayda_data_enrichment
    return fayda_data_enrichment


def _message():
    """message.py, imported when first needed (tests set their own)."""
    from openg2p_registry_farmer_extension.external_integrations.nidp import message
    return message


def checked_id(row: Mapping[str, Any]) -> tuple[str, str]:
    """(column, value) to ask with: the FAN, else the FIN, else the RID, spaces removed."""
    for column in ("foundational_id", "fin", "rid"):
        value = _message().compact(row.get(column))
        if value:
            return column, value
    return "", ""


def plan(kind: str, row: Mapping[str, Any], entry: Mapping[str, Any] | None, problem: str, today: date,
         holder: Callable[[str], str | None], sections: list) -> tuple[dict[str, Any], dict | None]:
    """(columns to write, photo to store) for the farmer's row from NIDP's entry, or `problem` when none."""
    lookup, message = _enrichment(), _message()
    column, value = checked_id(row)
    if not value:
        return {"fayda_validated": None, "fayda_response": None, "enrichment_status": None,
                "enrichment_remark": "Fayda: no ID to check"}, None
    if not (value.isdigit() and len(value) in lookup.ID_KINDS):
        return {"fayda_validated": False, "fayda_response": lookup.BAD_FORMAT, "enrichment_status": "FAILED",
                "enrichment_remark": "Fayda: not a 12, 16 or 29 digit ID"}, None
    if entry is None:
        return {"fayda_validated": False, "fayda_response": lookup.NIDP_ERROR, "enrichment_status": "FAILED",
                "enrichment_remark": f"Fayda: no answer, to be retried ({problem[:200]})"}, None

    verdict, values, photo, detail = lookup.read_answer(entry, value, str(row.get("language_spoken") or ""), today)
    fan = values.get("foundational_id", "")
    if verdict == "verified" and fan != value:
        other = holder(fan)
        if other:
            verdict, detail = "duplicate", f"FAN already held by {other}"
            values, photo = {"fayda_validated": False, "fayda_response": values["fayda_response"]}, None
    if verdict == "verified":
        values.update(enrichment_status="COMPLETED", enrichment_remark="Fayda: verified")
    else:
        values.update(enrichment_status="FAILED", enrichment_remark=f"Fayda: {verdict}, to be retried"
                      + (f" ({detail[:200]})" if detail else ""))
    if photo and row.get(message.PHOTO_FIELD):
        photo = None  # a photo already taken is kept

    if kind == "pending":
        if row.get("oan_draft_status") == "DRAFT":
            return draft_status_only(values, verdict), None
        return values, photo

    status = {key: v for key, v in values.items() if key in message.STATUS_FIELDS}
    if verdict != "verified":
        return status, None
    profile = {key: v for key, v in values.items() if key in message.PROFILE_FIELDS}
    changes, _ = message.route(profile, sections, message.FARMER_REGISTER_ID, dict(row))
    if changes or photo:
        # Approved details change through approval: the dedup service sends the change request.
        return {"fayda_validated": False, "fayda_response": values["fayda_response"], "enrichment_status": "FAILED",
                "enrichment_remark": "Fayda: verified; the new details go to approval through the dedup service"}, None
    return status, None


def draft_status_only(values: Mapping[str, Any], verdict: str) -> dict[str, Any]:
    """A draft takes the status only; a verified one is marked DRAFT_REMARK for its details on submission."""
    status = {key: v for key, v in values.items() if key in _enrichment().STATUS_FIELDS}
    if verdict == "verified":
        status["enrichment_remark"] = DRAFT_REMARK
    return status


def as_columns(values: Mapping[str, Any], columns: set[str]) -> dict[str, Any]:
    """The values the table has columns for, dates as dates, and the old age cleared with a new birth date."""
    out = {key: (date.fromisoformat(v) if key in DATE_FIELDS and isinstance(v, str) else v)
           for key, v in values.items() if key in columns}
    if "birth_date" in out:
        out.update({key: None for key in _message().CLEARED_WITH_BIRTH_DATE if key in columns})
    return out


class _Db:
    """The task's reads and writes."""

    def __init__(self):
        """Keep sqlalchemy's text() and a cache of each table's columns."""
        from sqlalchemy import text
        self.text = text
        self._columns: dict[str, set[str]] = {}

    async def due(self, session, limit: int) -> list[tuple[str, dict]]:
        """Up to `limit` (kind, row) pairs: intakes first, then registered farmers."""
        rows = [("pending", dict(r)) for r in (await session.execute(
            self.text(PENDING_SQL), {"limit": limit, "draft_remark": DRAFT_REMARK})).mappings()]
        if len(rows) < limit:
            rows += [("registered", dict(r)) for r in (await session.execute(
                self.text(REGISTERED_SQL), {"limit": limit - len(rows)})).mappings()]
        return rows

    async def sections(self, session) -> list:
        """The Farmer register's sections, as message.route() takes them."""
        message = _message()
        return [(r.section_id, r.tab_id, r.section_ui_schema) for r in await session.execute(
            self.text(message.SECTIONS_SQL), {"register": message.FARMER_REGISTER_ID})]

    async def holder(self, session, value: str, record: str, submission: str) -> str | None:
        """Another farmer holding the FAN, or None."""
        return (await session.execute(self.text(_enrichment().HOLDER_SQL), {
            "value": value, "record": record, "submission": submission})).scalar()

    async def columns(self, session, table: str) -> set[str]:
        """The table's columns, read once."""
        if table not in self._columns:
            self._columns[table] = set((await session.execute(
                self.text(_message().COLUMNS_SQL), {"table": table})).scalars().all())
        return self._columns[table]

    async def write(self, session, kind: str, row: Mapping[str, Any], values: dict[str, Any]) -> bool:
        """Update the row only if it is still waiting with the same ID; True when it was."""
        table = TABLES[kind]
        values = as_columns(values, await self.columns(session, table))
        column, value = checked_id(row)
        guard = "fayda_response = 'ID_CHANGED'"
        if kind == "pending":
            guard = "(fayda_response = 'ID_CHANGED' OR fayda_response IS NULL OR enrichment_remark = :draft_remark)"
            params_extra = {"draft_remark": DRAFT_REMARK}
        else:
            params_extra = {}
        params = {"record": str(row["internal_record_id"]), "checked": value, **params_extra}
        if column:
            guard += f" AND REPLACE(COALESCE({column}, ''), ' ', '') = :checked"
        if kind == "pending":
            guard += " AND submission_id::text = :submission"
            params["submission"] = row["oan_submission_id"]
        # Column names come from the table itself and fixed lists, never from input.
        sets = ", ".join(f"{key} = :v_{key}" for key in sorted(values))
        result = await session.execute(self.text(
            f"UPDATE {table} SET {sets} WHERE internal_record_id::text = :record AND {guard}"),
            {**params, **{f"v_{key}": v for key, v in values.items()}})
        return result.rowcount == 1


async def _recheck(session_maker, env: Mapping[str, str] | None = None, db=None, ask=None,
                   store=None, today: date | None = None) -> int:
    """One run: ask NIDP for a batch of due farmers and write each answer; returns the rows written."""
    env = os.environ if env is None else env
    lookup = _enrichment()
    if not lookup.is_enabled(env):
        return 0
    db = db or _Db()
    ask = ask or (lambda value: lookup.fetch_from_nidp(value, env, None, time.sleep))
    store = store or _store_document
    today = today or datetime.now(UTC).date()
    done = 0
    async with session_maker() as session:
        due = await db.due(session, BATCH_SIZE)
        sections = await db.sections(session) if any(kind == "registered" for kind, _ in due) else []
        await session.rollback()
    for kind, row in due:
        _, value = checked_id(row)
        entry, problem = None, ""
        if value.isdigit() and len(value) in lookup.ID_KINDS:
            try:
                entry = await asyncio.to_thread(ask, value)
            except lookup.NidpUnavailable as error:
                problem = str(error)
            except Exception as error:  # noqa: BLE001 - one farmer must not stop the batch
                problem = type(error).__name__
        async with session_maker() as session:
            try:
                record, submission = str(row["internal_record_id"]), str(row.get("oan_submission_id") or "")
                holders: dict[str, str | None] = {}
                for fan in _fans(entry, value):
                    holders[fan] = await db.holder(session, fan, record, submission)
                values, photo = plan(kind, row, entry, problem, today, holders.get, sections)
                if photo:
                    try:
                        values[_message().PHOTO_FIELD] = store(photo, session)
                    except Exception:  # noqa: BLE001 - the details are still worth saving
                        _logger.warning("Fayda recheck: the photo could not be stored", exc_info=True)
                if await db.write(session, kind, row, values):
                    done += 1
                await session.commit()
            except Exception:  # noqa: BLE001 - the next run takes it again
                await session.rollback()
                _logger.warning("Fayda recheck of a %s farmer failed", kind, exc_info=True)
    return done


def _fans(entry, value: str) -> list[str]:
    """The FAN the answer gives, when it differs from the ID asked (to check who holds it)."""
    data = entry.get("data") if isinstance(entry, dict) else None
    fan = _message().compact(data.get("fan")) if isinstance(data, dict) else ""
    return [fan] if fan and fan != value else []


def _store_document(photo: dict, session) -> str:
    """Store the Fayda photo as a registry document; its id."""
    from openg2p_registry_farmer_extension.common.records import store_document
    return store_document(photo, session, ACTOR)


def add_schedule(beat_app, worker_queue: str) -> None:
    """Schedule the task in beat every SCHEDULE_SECONDS."""
    schedule = dict(beat_app.conf.beat_schedule or {})
    schedule[SCHEDULE_KEY] = {"task": TASK_NAME, "schedule": SCHEDULE_SECONDS,
                              "options": {"queue": worker_queue}}
    beat_app.conf.beat_schedule = schedule


def _register_worker_task(worker_app) -> None:
    """Register the Celery task, with its own database engine."""
    state = {}

    def session_maker():
        """A new session; NullPool, as each run has its own event loop."""
        if "maker" not in state:
            from openg2p_registry_celery_worker.engine import Engine
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
            from sqlalchemy.pool import NullPool

            engine = create_async_engine(Engine.construct_async_db_datasource(), poolclass=NullPool)
            state["maker"] = async_sessionmaker(bind=engine, expire_on_commit=False)
        return state["maker"]()

    @worker_app.task(name=TASK_NAME)
    def farmer_fayda_recheck_worker():
        """The Celery task: one recheck on a new event loop; returns the rows written."""
        loop = asyncio.new_event_loop()
        try:
            done = loop.run_until_complete(_recheck(session_maker))
        finally:
            loop.close()
        if done:
            _logger.info("Fayda recheck: %d farmer(s) with a changed or unchecked ID checked", done)
        return done


_installed: dict = {}


def install() -> None:
    """Register the task in the worker, or schedule it in the beat producer. Idempotent."""
    worker = sys.modules.get("openg2p_registry_celery_worker.app")
    if worker is not None and not _installed.get("worker"):
        _register_worker_task(worker.celery_app)
        _installed["worker"] = True
    beat = sys.modules.get("openg2p_registry_celery_beat.app")
    if beat is not None:
        from openg2p_registry_celery_beat.config import Settings

        add_schedule(beat.celery_app, Settings.get_config().worker_queue)
