"""Look up in NRLAIS every land that has a Land ID and no NRLAIS answer: the one place that makes
sure a land added or given another Land ID is checked, whatever its source and wherever it is.

A land is due when it has a Land ID and no nrlais_status, on a form still draft or awaiting
approval or in the register. That covers every way a land comes in or changes:

- a land added by ODK, Pula, Imported Records, a file import, the staff UI's form or a change
  request has no NRLAIS result of its own: only NRLAIS writes one (land_lookup.py), so a land the
  enrichers' inline lookup could not answer is due too;
- a land given another Land ID loses its result: on a form when it is saved
  (g2p_intake_form_data_service_farmer.without_stale_nrlais), in the register when the change
  request is approved (land_lookup.stale_in_register).

Other edits (size, unit, remark) keep NRLAIS's result, so they are not overwritten by it.
The enrichers and Pula's updates still look their lands up at arrival (land_lookup.enrich_lands);
this task is what catches everything else. Forms are taken before the register.

Each land is looked up as Validate does (land_lookup.look_up: NRLAIS directly, then the land
service) and a found or not-found answer is saved as NRLAIS's messages are
(NrlaisIngestService.save_change): on the form, whose own approval covers it, or for a land of the
register as a change request by NRLAIS_ACTOR that AWE approves at once (awe_change_source.py).

No answer, a refused save or Master Data down leaves the land as it was; it is asked again after a
delay that doubles up to RETRY_MAX_SECONDS (per worker process). Scheduled by beat on the worker
every SCHEDULE_SECONDS, like fayda_recheck.py. Off unless OAN_LAND_LOOKUP_ENABLED is true.
"""
import asyncio
import logging
import os
import sys
import time
from collections.abc import Callable, Mapping

from .land_lookup import Land, _enabled, look_up

_logger = logging.getLogger(__name__)

TASK_NAME = "farmer_land_recheck_worker"
SCHEDULE_KEY = "farmer_land_recheck_beat_producer"
SCHEDULE_SECONDS = 60
BATCH_SIZE = 10
RETRY_SECONDS = 300
RETRY_MAX_SECONDS = 6 * 3600

# The source of this task's change requests for lands of the register (as land_validate.VALIDATE_SOURCE).
RECHECK_SOURCE = "oan-land-recheck"

# Lands with a Land ID and no NRLAIS answer: on forms still draft or awaiting approval, then in
# the register. Unlike the land service's view (land_candidates.sql) a form's land needs no size
# or unit: NRLAIS is asked by Land ID alone.
DUE_SQL = """
    SELECT land_internal_record_id, farmer_internal_record_id, land_id, farmer_id,
           farmer_geo_code_hierarchy_json
      FROM (
        SELECT l.internal_record_id::text AS land_internal_record_id,
               l.link_internal_record_id AS farmer_internal_record_id,
               btrim(l.land_id) AS land_id,
               coalesce(f.functional_record_id, s.application_reference) AS farmer_id,
               f.geo_code_hierarchy_json AS farmer_geo_code_hierarchy_json,
               0 AS place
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
        UNION ALL
        SELECT l.internal_record_id::text, l.link_internal_record_id, btrim(l.land_id),
               f.functional_record_id, f.geo_code_hierarchy_json, 1
          FROM g2p_register_lands l
          LEFT JOIN g2p_register_farmers f ON f.internal_record_id = l.link_internal_record_id
         WHERE l.record_status = 'ACTIVE'
           AND l.link_internal_record_id IS NOT NULL
           AND COALESCE(btrim(l.land_id), '') <> ''
           AND COALESCE(btrim(l.nrlais_status), '') = ''
      ) due
     WHERE NOT (land_internal_record_id = ANY(CAST(:skip AS text[])))
     ORDER BY place
     LIMIT :limit
"""

# land internal_record_id -> (when to ask again, the delay used)
_waiting: dict[str, tuple[float, float]] = {}


def _skipped(now: float) -> list[str]:
    """The lands not to ask yet. A land past its time keeps its delay, to double on the next
    failure, until it has not come back for RETRY_MAX_SECONDS (approved, edited, answered)."""
    for key in [key for key, (at, _) in _waiting.items() if at + RETRY_MAX_SECONDS <= now]:
        del _waiting[key]
    return [key for key, (at, _) in _waiting.items() if at > now]


def _wait(land_id: str, now: float) -> None:
    delay = min(_waiting[land_id][1] * 2, RETRY_MAX_SECONDS) if land_id in _waiting else RETRY_SECONDS
    _waiting[land_id] = (now + delay, delay)


class _Db:
    """The task's reads and writes."""

    async def due(self, session, limit: int, skip: list[str]) -> list[Land]:
        from sqlalchemy import text

        rows = await session.execute(text(DUE_SQL), {"limit": limit, "skip": skip})
        return [Land(str(r[0]), str(r[1]), str(r[2]), r[3], r[4]) for r in rows]

    async def save(self, session, land: Land, fields: dict) -> str:
        """Save the values as NRLAIS's messages are: on the land's form (INTAKE_FORM_PREFIX + its
        submission id) or, for a land of the register, as a change request (its id)."""
        from .ingestion_pipeline.nrlais_ingest import NRLAIS_ACTOR, NrlaisIngestService, parse_change

        change = parse_change({"farmer_internal_record_id": land.farmer_internal_record_id,
                               "section_id": "farmer_lands",
                               "rows": [{"internal_record_id": land.internal_record_id, **fields}]})
        return await NrlaisIngestService.save_change(change, session, source_partner_id=RECHECK_SOURCE,
                                                     created_by=NRLAIS_ACTOR)


async def _recheck(session_maker, env: Mapping[str, str] | None = None, db=None,
                   ask: Callable[[Land], dict | None] | None = None,
                   clock: Callable[[], float] = time.monotonic) -> int:
    env = os.environ if env is None else env
    if not _enabled(env):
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
                saved_as = await db.save(session, land, fields)
                await session.commit()
            except Exception as error:  # noqa: BLE001 - asked again after a delay
                await session.rollback()
                _wait(land.internal_record_id, clock())
                _logger.warning("Land recheck: %s not saved: %s", land.internal_record_id,
                                getattr(error, "message", None) or type(error).__name__)
                continue
        _waiting.pop(land.internal_record_id, None)
        saved += 1
        _logger.info("Land recheck: %s %s, saved as %s", land.internal_record_id,
                     fields.get("nrlais_status"), saved_as)
    return saved


def add_schedule(beat_app, worker_queue: str) -> None:
    schedule = dict(beat_app.conf.beat_schedule or {})
    schedule[SCHEDULE_KEY] = {"task": TASK_NAME, "schedule": SCHEDULE_SECONDS,
                              "options": {"queue": worker_queue}}
    beat_app.conf.beat_schedule = schedule


def _register_worker_task(worker_app) -> None:
    state = {}

    def engine():
        # A connection per run (NullPool), as fayda_recheck.py: each task runs its own loop.
        if "engine" not in state:
            from openg2p_registry_celery_worker.engine import Engine
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
            from sqlalchemy.pool import NullPool

            state["engine"] = create_async_engine(Engine.construct_async_db_datasource(), poolclass=NullPool)
            state["maker"] = async_sessionmaker(bind=state["engine"], expire_on_commit=False)
        return state["engine"]

    def session_maker():
        engine()
        return state["maker"]()

    async def run():
        # The form save checks coded values with the section rules, read through the API's
        # engine (register_domain.services._load); the worker has its own. Set for this run only.
        from openg2p_fastapi_common.context import dbengine

        if dbengine.get() is None:
            dbengine.set(engine())
        return await _recheck(session_maker)

    @worker_app.task(name=TASK_NAME)
    def farmer_land_recheck_worker():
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
