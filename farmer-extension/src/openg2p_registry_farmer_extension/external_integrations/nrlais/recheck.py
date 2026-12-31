"""Worker task: look up in NRLAIS every land on a draft or pending form with a Land ID and no NRLAIS answer.

Answers are saved on the form; failures are retried after a doubling delay. Off unless OAN_LAND_LOOKUP_ENABLED.
"""
import asyncio
import logging
import os
import sys
import time
from collections.abc import Callable, Mapping

from .land_data_enrichment import is_enabled
from .lookup import Land, look_up

_logger = logging.getLogger(__name__)

TASK_NAME = "farmer_land_recheck_worker"
SCHEDULE_KEY = "farmer_land_recheck_beat_producer"
SCHEDULE_SECONDS = 60
BATCH_SIZE = 10
RETRY_SECONDS = 300
RETRY_MAX_SECONDS = 6 * 3600

# Due lands: on a draft or pending form, with a Land ID and no nrlais_status (no size or unit needed).
DUE_SQL = """
    SELECT l.internal_record_id::text AS land_internal_record_id,
           l.link_internal_record_id AS farmer_internal_record_id,
           btrim(l.land_id) AS land_id,
           coalesce(f.functional_record_id, s.application_reference) AS farmer_id,
           f.geo_code_hierarchy_json AS farmer_geo_code_hierarchy_json
      FROM g2p_intake_form_lands l
      JOIN g2p_intake_form_submissions s ON s.submission_id = l.submission_id
      LEFT JOIN g2p_intake_form_farmers f ON f.submission_id = l.submission_id
                                         AND f.internal_record_id = l.link_internal_record_id
     WHERE s.approval_status = 'PENDING'
       AND l.record_status = 'ACTIVE'
       AND NOT EXISTS (SELECT 1 FROM g2p_register_lands r WHERE r.internal_record_id = l.internal_record_id)
       AND l.link_internal_record_id IS NOT NULL
       AND COALESCE(btrim(l.land_id), '') <> ''
       AND COALESCE(btrim(l.nrlais_status), '') = ''
       AND NOT (l.internal_record_id::text = ANY(CAST(:skip AS text[])))
     ORDER BY s.draft_status = 'FINAL' DESC
     LIMIT :limit
"""

# land internal_record_id -> (when to ask again, the delay used)
_waiting: dict[str, tuple[float, float]] = {}


def _skipped(now: float) -> list[str]:
    """The lands still waiting out their delay; forgets those not seen for RETRY_MAX_SECONDS."""
    for key in [key for key, (at, _) in _waiting.items() if at + RETRY_MAX_SECONDS <= now]:
        del _waiting[key]
    return [key for key, (at, _) in _waiting.items() if at > now]


def _wait(land_id: str, now: float) -> None:
    """Delay a failed land's next lookup, doubling each time up to RETRY_MAX_SECONDS."""
    delay = min(_waiting[land_id][1] * 2, RETRY_MAX_SECONDS) if land_id in _waiting else RETRY_SECONDS
    _waiting[land_id] = (now + delay, delay)


class _Db:
    """The task's database reads and writes, replaceable in tests."""

    async def due(self, session, limit: int, skip: list[str]) -> list[Land]:
        """Up to `limit` due lands, submitted forms first, leaving out `skip`."""
        from sqlalchemy import text

        rows = await session.execute(text(DUE_SQL), {"limit": limit, "skip": skip})
        return [Land(str(r[0]), str(r[1]), str(r[2]), r[3], r[4]) for r in rows]

    async def save(self, session, land: Land, fields: dict) -> str | None:
        """Save the values on the land's form; its submission id, or None once the land is in the register."""
        from .ingest import NrlaisIngestService, parse_change

        change = parse_change({"farmer_internal_record_id": land.farmer_internal_record_id,
                               "section_id": "farmer_lands",
                               "rows": [{"internal_record_id": land.internal_record_id, **fields}]})
        return await NrlaisIngestService._save_on_form(change, session)


async def _recheck(session_maker, env: Mapping[str, str] | None = None, db=None,
                   ask: Callable[[Land], dict | None] | None = None,
                   clock: Callable[[], float] = time.monotonic) -> int:
    """One run: look up a batch of due lands and save each answer on its form; returns the lands saved."""
    env = os.environ if env is None else env
    if not is_enabled(env):
        return 0
    db = db or _Db()
    ask = ask or (lambda land: look_up(land, env, f"recheck:{land.internal_record_id}"))
    async with session_maker() as session:
        due = await db.due(session, BATCH_SIZE, _skipped(clock()))
        await session.rollback()
    saved = 0
    for land in due:
        try:
            fields = await asyncio.to_thread(ask, land)
        except Exception:  # noqa: BLE001 - look_up never raises; one land must not stop the batch
            _logger.warning("Land recheck: the lookup of %s failed", land.internal_record_id, exc_info=True)
            fields = None
        if fields is None:
            _wait(land.internal_record_id, clock())
            continue
        async with session_maker() as session:
            try:
                form = await db.save(session, land, fields)
                await session.commit()
            except Exception as error:  # noqa: BLE001 - asked again after a delay
                await session.rollback()
                _wait(land.internal_record_id, clock())
                _logger.warning("Land recheck: %s not saved: %s", land.internal_record_id,
                                getattr(error, "message", None) or type(error).__name__)
                continue
        _waiting.pop(land.internal_record_id, None)
        if form:
            saved += 1
            _logger.info("Land recheck: %s %s, saved on form %s", land.internal_record_id,
                         fields.get("nrlais_status"), form)
        else:
            _logger.info("Land recheck: %s is in the register now; left to the land service",
                         land.internal_record_id)
    return saved


def add_schedule(beat_app, worker_queue: str) -> None:
    """Schedule the task in beat every SCHEDULE_SECONDS."""
    schedule = dict(beat_app.conf.beat_schedule or {})
    schedule[SCHEDULE_KEY] = {"task": TASK_NAME, "schedule": SCHEDULE_SECONDS,
                              "options": {"queue": worker_queue}}
    beat_app.conf.beat_schedule = schedule


def _register_worker_task(worker_app) -> None:
    """Register the Celery task, with its own database engine."""
    state = {}

    def engine():
        """The task's engine, made once; NullPool, as each run has its own event loop."""
        if "engine" not in state:
            from openg2p_registry_celery_worker.engine import Engine
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
            from sqlalchemy.pool import NullPool

            state["engine"] = create_async_engine(Engine.construct_async_db_datasource(), poolclass=NullPool)
            state["maker"] = async_sessionmaker(bind=state["engine"], expire_on_commit=False)
        return state["engine"]

    def session_maker():
        """A new session on the task's engine."""
        engine()
        return state["maker"]()

    async def run():
        """One recheck, with the engine the coded-value check reads section rules through."""
        from openg2p_fastapi_common.context import dbengine

        if dbengine.get() is None:
            dbengine.set(engine())
        return await _recheck(session_maker)

    @worker_app.task(name=TASK_NAME)
    def farmer_land_recheck_worker():
        """The Celery task: one recheck on a new event loop; returns the lands saved."""
        loop = asyncio.new_event_loop()
        try:
            saved = loop.run_until_complete(run())
        finally:
            loop.close()
        if saved:
            _logger.info("Land recheck: %d land(s) saved with their NRLAIS answer", saved)
        return saved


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
