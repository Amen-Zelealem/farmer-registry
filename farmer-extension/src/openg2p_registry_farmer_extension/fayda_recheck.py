"""Ask NIDP for farmers whose Fayda ID changed (fayda_response ID_CHANGED), and for intakes,
draft or submitted, whose Fayda ID was never checked.

67_fayda_id_changed.sql resets the Fayda status whenever a FAN, FIN or RID changes, by any
path. This task, scheduled by beat on the worker every 30 seconds like fr_id_republish.py,
takes those farmers and asks NIDP directly, as the arrival check does (nidp_lookup.py).

It also takes intakes, draft or submitted for approval, that have a FAN, FIN or RID but no
Fayda status (fayda_response empty). The arrival check runs in the Partner API enrichers only,
so an intake entered in the staff UI is unchecked; the trigger does not fire when a row is
first saved with its ID. Only NIDP's code writes the status (nidp_lookup.py), so an ID typed or
changed on any form, by staff or a partner, comes here. These intakes are checked as an
ID_CHANGED intake is:

* draft intake: the status only (DRAFT_STATUS_ONLY): staff may be editing the farmer, and a page
  opened before the check would save its older details back under a verified status. A verified
  draft gets DRAFT_REMARK, and once it is submitted it is asked again and its details written;
* submitted intake: the answer is written on the intake row, details and photo included;
* approved farmer: the status fields are written. When the verified details differ from the
  farmer's, or the farmer has no photo, they need a change request: the farmer is left
  unverified and the national ID dedup service, which signs its messages, sends it through
  the Partner API (nidp_ingest.py) on its next run.

Anything not verified (rejected, no answer, duplicate FAN, ...) is left for the dedup service,
as on arrival: NIDP_ERROR with fayda_validated false is how a farmer NIDP did not answer for is
handed to it. Every outcome replaces ID_CHANGED or the empty status, so a farmer is taken once
per change.

A slow or absent NIDP must not hold the worker, as in land_recheck.py: NIDP is asked with at most
WORKER_RETRIES retries (fewer when OAN_NIDP_LOOKUP_MAX_RETRIES says so), a run takes no new farmer
after RUN_SECONDS (the rest wait for the next run), and a farmer whose answer could not be saved is
asked again after a delay that doubles up to RETRY_MAX_SECONDS (per worker process).
Off unless OAN_NIDP_LOOKUP_ENABLED is true; then the dedup service takes these farmers too.

The deciding (plan) has no platform imports, so it can be tested on its own.
"""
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
# A run stops taking farmers after this, so runs do not pile up behind a slow NIDP.
RUN_SECONDS = 25
# Retries of one NIDP call in this task; the arrival check keeps OAN_NIDP_LOOKUP_MAX_RETRIES.
WORKER_RETRIES = 1
RETRY_SECONDS = 300
RETRY_MAX_SECONDS = 6 * 3600
ID_CHANGED = "ID_CHANGED"
# A verified draft's remark: its details are written once it is submitted (plan, PENDING_SQL).
DRAFT_REMARK = "Fayda: verified on the draft; the details are added when it is submitted"
# An intake's row is due when its ID changed, or when it has an ID that was never checked.
PENDING_DUE = """(f.fayda_response = 'ID_CHANGED' OR (f.fayda_response IS NULL AND COALESCE(
        NULLIF(REPLACE(f.foundational_id, ' ', ''), ''), NULLIF(REPLACE(f.fin, ' ', ''), ''),
        NULLIF(REPLACE(f.rid, ' ', ''), '')) IS NOT NULL))"""
# ... or, once submitted, when it was verified as a draft and its details wait (DRAFT_REMARK).
SUBMITTED_DUE = "(s.draft_status = 'FINAL' AND f.enrichment_remark = :draft_remark)"
FARMER_REGISTER_ID = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
PHOTO_FIELD = "record_image_document_id"
ACTOR = "Fayda recheck"

PENDING_SQL = """
    SELECT f.*, s.submission_id::text AS oan_submission_id, s.draft_status AS oan_draft_status
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE (""" + PENDING_DUE + " OR " + SUBMITTED_DUE + """) AND s.approval_status = 'PENDING'
       AND NOT (f.internal_record_id::text = ANY(CAST(:skip AS text[])))
     ORDER BY s.draft_status = 'FINAL' DESC
     LIMIT :limit
"""
REGISTERED_SQL = """
    SELECT f.* FROM g2p_register_farmers f
     WHERE f.fayda_response = 'ID_CHANGED' AND COALESCE(f.record_status, '') <> 'ARCHIVED'
       AND NOT (f.internal_record_id::text = ANY(CAST(:skip AS text[])))
     LIMIT :limit
"""
# Another farmer, registered or pending, holding the FAN (as form_integrity.check_fayda_id_unique).
HOLDER_SQL = """
    SELECT 'registered:' || f.internal_record_id::text
      FROM g2p_register_farmers f
     WHERE REPLACE(f.foundational_id, ' ', '') = :value AND f.internal_record_id::text <> :record
       AND COALESCE(f.record_status, '') <> 'ARCHIVED'
    UNION ALL
    SELECT 'pending:' || s.submission_id::text
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE REPLACE(f.foundational_id, ' ', '') = :value AND s.submission_id::text <> :submission
       AND s.draft_status = 'FINAL' AND s.approval_status = 'PENDING'
     LIMIT 1
"""
COLUMNS_SQL = """
    SELECT column_name FROM information_schema.columns
     WHERE table_schema = current_schema() AND table_name = :table
"""
SECTIONS_SQL = """
    SELECT s.section_id, ts.tab_id, s.section_ui_schema
      FROM g2p_register_sections s
      LEFT JOIN LATERAL (SELECT tab_id FROM g2p_register_ui_tab_sections t
                          WHERE t.section_id = s.section_id ORDER BY tab_id LIMIT 1) ts ON TRUE
     WHERE s.register_id = :register AND s.section_register_id = :register
"""
TABLES = {"pending": "g2p_intake_form_farmers", "registered": "g2p_register_farmers"}
DATE_FIELDS = ("birth_date", "foundational_id_expiry_date")
CLEARED_WITH_BIRTH_DATE = ("birth_date_ec", "estimated_age")


# farmer internal_record_id -> (when to ask again, the delay used)
_waiting: dict[str, tuple[float, float]] = {}


def _skipped(now: float) -> list[str]:
    """The farmers not to ask yet (as land_recheck._skipped)."""
    for key in [key for key, (at, _) in _waiting.items() if at + RETRY_MAX_SECONDS <= now]:
        del _waiting[key]
    return [key for key, (at, _) in _waiting.items() if at > now]


def _wait(record: str, now: float) -> None:
    delay = min(_waiting[record][1] * 2, RETRY_MAX_SECONDS) if record in _waiting else RETRY_SECONDS
    _waiting[record] = (now + delay, delay)


def worker_env(env: Mapping[str, str]) -> dict[str, str]:
    """The settings this task asks NIDP with: at most WORKER_RETRIES retries."""
    retries = int(_lookup()._number(env, "OAN_NIDP_LOOKUP_MAX_RETRIES", 3, 0, 5))
    return {**env, "OAN_NIDP_LOOKUP_MAX_RETRIES": str(min(retries, WORKER_RETRIES))}


def _lookup():
    from openg2p_registry_farmer_extension import nidp_lookup
    return nidp_lookup


def _message():
    from openg2p_registry_farmer_extension.ingestion_pipeline import nidp_message
    return nidp_message


def checked_id(row: Mapping[str, Any]) -> tuple[str, str]:
    """(column, value) to ask with: the FAN, else the FIN, else the RID, spaces removed."""
    for column in ("foundational_id", "fin", "rid"):
        value = "".join(str(row.get(column) or "").split())
        if value:
            return column, value
    return "", ""


def plan(kind: str, row: Mapping[str, Any], entry: Mapping[str, Any] | None, problem: str, today: date,
         holder: Callable[[str], str | None], sections: list) -> tuple[dict[str, Any], dict | None]:
    """The columns to write on the farmer's row, and the photo to store (pending farmers only).

    entry is NIDP's answer for the farmer's ID; problem says why there is none.
    """
    lookup, message = _lookup(), _message()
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

    verdict, values, photo, detail = lookup._read(entry, value, str(row.get("language_spoken") or ""), today)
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
    if photo and row.get(PHOTO_FIELD):
        photo = None  # a photo already taken is kept

    if kind == "pending":
        if row.get("oan_draft_status") == "DRAFT":
            return draft_status_only(values, verdict), None
        return values, photo

    status = {key: v for key, v in values.items() if key in message.STATUS_FIELDS}
    if verdict != "verified":
        return status, None
    profile = {key: v for key, v in values.items() if key in message.PROFILE_FIELDS}
    changes, _ = message.route(profile, sections, FARMER_REGISTER_ID, dict(row))
    if changes or photo:
        # Approved details change through approval: the dedup service sends the change request.
        return {"fayda_validated": False, "fayda_response": values["fayda_response"], "enrichment_status": "FAILED",
                "enrichment_remark": "Fayda: verified; the new details go to approval through the dedup service"}, None
    return status, None


def draft_status_only(values: Mapping[str, Any], verdict: str) -> dict[str, Any]:
    """What a draft takes from an answer: the status, no details or photo. A verified draft is
    marked DRAFT_REMARK, so its details are written once it is submitted."""
    status = {key: v for key, v in values.items() if key in _lookup().STATUS_FIELDS}
    if verdict == "verified":
        status["enrichment_remark"] = DRAFT_REMARK
    return status


def as_columns(values: Mapping[str, Any], columns: set[str]) -> dict[str, Any]:
    out = {key: (date.fromisoformat(v) if key in DATE_FIELDS and isinstance(v, str) else v)
           for key, v in values.items() if key in columns}
    if "birth_date" in out:
        out.update({key: None for key in CLEARED_WITH_BIRTH_DATE if key in columns})
    return out


class _Db:
    """The task's reads and writes."""

    def __init__(self):
        from sqlalchemy import text
        self.text = text
        self._columns: dict[str, set[str]] = {}

    async def due(self, session, limit: int, skip: list[str]) -> list[tuple[str, dict]]:
        rows = [("pending", dict(r)) for r in (await session.execute(
            self.text(PENDING_SQL), {"limit": limit, "draft_remark": DRAFT_REMARK, "skip": skip})).mappings()]
        if len(rows) < limit:
            rows += [("registered", dict(r)) for r in (await session.execute(
                self.text(REGISTERED_SQL), {"limit": limit - len(rows), "skip": skip})).mappings()]
        return rows

    async def sections(self, session) -> list:
        return [(r.section_id, r.tab_id, r.section_ui_schema) for r in await session.execute(
            self.text(SECTIONS_SQL), {"register": FARMER_REGISTER_ID})]

    async def holder(self, session, value: str, record: str, submission: str) -> str | None:
        return (await session.execute(self.text(HOLDER_SQL), {
            "value": value, "record": record, "submission": submission})).scalar()

    async def columns(self, session, table: str) -> set[str]:
        if table not in self._columns:
            self._columns[table] = set((await session.execute(
                self.text(COLUMNS_SQL), {"table": table})).scalars().all())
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
                   store=None, today: date | None = None,
                   clock: Callable[[], float] = time.monotonic) -> int:
    env = os.environ if env is None else env
    lookup = _lookup()
    if not lookup._enabled(env):
        return 0
    db = db or _Db()
    if ask is None:
        asking = worker_env(env)

        def ask(value: str) -> dict:
            return lookup._ask(value, asking, None, time.sleep)
    store = store or _store_document
    today = today or datetime.now(UTC).date()
    done = 0
    started = clock()
    async with session_maker() as session:
        due = await db.due(session, BATCH_SIZE, _skipped(started))
        sections = await db.sections(session) if any(kind == "registered" for kind, _ in due) else []
        await session.rollback()
    for kind, row in due:
        if clock() - started >= RUN_SECONDS:
            break  # the rest are taken by the next run
        _, value = checked_id(row)
        entry, problem = None, ""
        if value.isdigit() and len(value) in lookup.ID_KINDS:
            try:
                entry = await asyncio.to_thread(ask, value)
            except lookup._Unavailable as error:
                problem = str(error)
            except Exception as error:  # noqa: BLE001 - one farmer must not stop the batch
                problem = type(error).__name__
        record, submission = str(row["internal_record_id"]), str(row.get("oan_submission_id") or "")
        async with session_maker() as session:
            try:
                holders: dict[str, str | None] = {}
                for fan in _fans(entry, value):
                    holders[fan] = await db.holder(session, fan, record, submission)
                values, photo = plan(kind, row, entry, problem, today, holders.get, sections)
                if photo:
                    try:
                        values[PHOTO_FIELD] = store(photo, session)
                    except Exception:  # noqa: BLE001 - the details are still worth saving
                        _logger.warning("Fayda recheck: the photo could not be stored", exc_info=True)
                written = await db.write(session, kind, row, values)
                await session.commit()
            except Exception:  # noqa: BLE001 - asked again after a delay
                await session.rollback()
                _wait(record, clock())
                _logger.warning("Fayda recheck of a %s farmer failed", kind, exc_info=True)
                continue
        _waiting.pop(record, None)
        if written:
            done += 1
    return done


def _fans(entry, value: str) -> list[str]:
    """The FAN the answer gives, when it differs from the ID asked (to check who holds it)."""
    data = entry.get("data") if isinstance(entry, dict) else None
    fan = "".join(str((data or {}).get("fan") or "").split()) if isinstance(data, dict) else ""
    return [fan] if fan and fan != value else []


def _store_document(photo: dict, session) -> str:
    from openg2p_registry_farmer_extension.ingestion_pipeline.documents import store_document
    return store_document(photo, session, ACTOR)


def add_schedule(beat_app, worker_queue: str) -> None:
    schedule = dict(beat_app.conf.beat_schedule or {})
    schedule[SCHEDULE_KEY] = {"task": TASK_NAME, "schedule": SCHEDULE_SECONDS,
                              "options": {"queue": worker_queue}}
    beat_app.conf.beat_schedule = schedule


def _register_worker_task(worker_app) -> None:
    state = {}

    def session_maker():
        # A connection per run (NullPool), as fr_id_republish.py: each task runs its own loop.
        if "maker" not in state:
            from openg2p_registry_celery_worker.engine import Engine
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
            from sqlalchemy.pool import NullPool

            engine = create_async_engine(Engine.construct_async_db_datasource(), poolclass=NullPool)
            state["maker"] = async_sessionmaker(bind=engine, expire_on_commit=False)
        return state["maker"]()

    @worker_app.task(name=TASK_NAME)
    def farmer_fayda_recheck_worker():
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
