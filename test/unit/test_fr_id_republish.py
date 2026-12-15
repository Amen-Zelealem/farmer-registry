"""The functional-id re-publish: which farmers it picks, the ids it uses, how it hooks into celery.

Runs without the platform: the selection query runs on SQLite with the columns it reads, the
templates render with Jinja the way the registry renders them, and celery apps are stand-ins.
"""

import importlib.util
import json
import re
import sqlite3
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from jinja2 import ChainableUndefined, Environment

ROOT = Path(__file__).resolve().parents[2]
EXTENSION = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
TEMPLATES = EXTENSION / "templates"


def _load():
    spec = importlib.util.spec_from_file_location("fr_id_republish", EXTENSION / "fr_id_republish.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


republish = _load()
REGISTER = republish.FARMER_REGISTER_ID


def _db():
    db = sqlite3.connect(":memory:")
    db.create_function("regexp", 2, lambda pattern, value: value is not None and bool(re.fullmatch(pattern, value)))
    db.executescript("""
        CREATE TABLE g2p_register_farmers (internal_record_id TEXT PRIMARY KEY, functional_record_id TEXT);
        CREATE TABLE outgoing_raw_data_payloads (payload_id TEXT PRIMARY KEY, raw_data_json TEXT);
        CREATE TABLE outgoing_raw_data (outgest_id TEXT PRIMARY KEY, payload_id TEXT, register_id TEXT,
                                        internal_record_id TEXT, created_at TEXT);
    """)
    return db


def _farmer(db, irid, fid):
    db.execute("INSERT INTO g2p_register_farmers VALUES (?, ?)", (irid, fid))


NOW = datetime(2026, 11, 16, 10, 0)


def _snapshot(db, payload, irid, fid, register=REGISTER, created_at=NOW - timedelta(hours=1)):
    db.execute("INSERT INTO outgoing_raw_data_payloads VALUES (?, ?)",
               (payload, json.dumps({"internal_record_id": irid, "functional_record_id": fid})))
    for topic in ("a", "b"):  # one outgoing row per active topic, as the platform writes them
        db.execute("INSERT INTO outgoing_raw_data VALUES (?, ?, ?, ?, ?)",
                   (f"{payload}:{topic}", payload, register, irid, created_at.isoformat(sep=" ")))


def _pending(db, limit=republish.BATCH_SIZE):
    # SQLite takes the same :name binds as SQLAlchemy's text().
    params = republish.pending_params(limit, now=NOW)
    params["since"] = params["since"].isoformat(sep=" ")  # Postgres compares timestamps; SQLite compares this text
    sql = republish.PENDING_SQL.replace(" ~ ", " REGEXP ")
    return [row[0] for row in db.execute(sql, params)]


def test_picks_a_farmer_whose_only_notice_carried_the_placeholder():
    db = _db()
    _farmer(db, "f-1", "FR-0000000001")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc")
    assert _pending(db) == ["f-1"]


def test_skips_placeholder_notices_older_than_the_scan_window():
    db = _db()
    _farmer(db, "f-1", "FR-0000000001")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc",
              created_at=NOW - timedelta(days=republish.SCAN_DAYS, hours=1))
    assert _pending(db) == []


def test_skips_a_farmer_already_sent_with_its_functional_id():
    db = _db()
    _farmer(db, "f-1", "FR-0000000001")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc")
    _snapshot(db, f"cr-1:{REGISTER}:f-1", "f-1", "FR-0000000001")
    assert _pending(db) == []


def test_skips_a_farmer_still_waiting_for_its_functional_id():
    db = _db()
    _farmer(db, "f-1", "TEMP-abc")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc")
    assert _pending(db) == []


def test_republishes_a_farmer_once():
    db = _db()
    _farmer(db, "f-1", "FR-0000000001")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc")
    # The re-publish payload exists, its transformation has not filled the snapshot in yet.
    db.execute("INSERT INTO outgoing_raw_data_payloads VALUES (?, ?)", (republish.payload_id("f-1"), "{}"))
    assert _pending(db) == []


def test_ignores_other_registers_and_farmers_never_published():
    db = _db()
    _farmer(db, "f-1", "FR-0000000001")
    _farmer(db, "f-2", "FR-0000000002")
    _snapshot(db, "intake-1:other-register:f-1", "f-1", "TEMP-abc", register="other-register")
    assert _pending(db) == []


def test_batch_is_limited():
    db = _db()
    for n in range(3):
        _farmer(db, f"f-{n}", f"FR-{n:010d}")
        _snapshot(db, f"intake-{n}:{REGISTER}:f-{n}", f"f-{n}", f"TEMP-{n}")
    picked = _pending(db, limit=2)
    assert len(picked) == 2 and set(picked) <= {"f-0", "f-1", "f-2"}


def test_republish_payload_id_never_collides_with_the_intake_one():
    intake_payload = f"9f1c2e4a-0000-4000-8000-000000000000:{REGISTER}:f-1"
    assert republish.payload_id("f-1") != intake_payload
    assert republish.payload_id("f-1") == f"republish-fr-id:f-1:{REGISTER}:f-1"
    assert republish.payload_id("f-1") != republish.payload_id("f-2")


def _notice(template_name, functional_id):
    env = Environment(undefined=ChainableUndefined)
    template = env.from_string(template_name.read_text(encoding="utf-8"))
    farmer = {"internal_record_id": "069999d6-c45a-4360-af58-a119e09fb84a", "functional_record_id": functional_id,
              "foundational_id": "1234567890123456", "last_approved_at": "2026-11-11 07:07:57.887356"}
    return json.loads(template.render(expanded=farmer))


@pytest.mark.parametrize("template", [
    TEMPLATES / "farmer_registry_farmer_profile_changed_v1.j2",
    TEMPLATES / "farmer_reference_changed_v1.j2",
    TEMPLATES / "farmer_registry_farmer_profile_v1.j2",
    ROOT / "integrations/farmer-reference/notification.json.j2",
])
def test_notice_templates_pass_the_farmer_id_to_the_publisher(template):
    notice = _notice(template, "FR-0000000001")
    assert notice["farmer_id"] == "FR-0000000001"
    if "farmer_reference" in notice:
        assert notice["farmer_reference"]["farmer_id"] == "FR-0000000001"
    assert 0 < len(notice["event_id"]) <= 256
    assert _notice(template, "TEMP-0f3a")["farmer_id"] == "TEMP-0f3a"
    assert _notice(template, "FR-000000000001")["farmer_id"] == "FR-000000000001"


def test_beat_schedule_keeps_the_native_entries_and_targets_the_worker_queue():
    native = {"outgest_data_publish_beat_producer": {"task": "outgest_data_publish_beat_producer", "schedule": 20}}
    app = types.SimpleNamespace(conf=types.SimpleNamespace(beat_schedule=dict(native)))
    republish.add_schedule(app, "registry_worker_queue")
    republish.add_schedule(app, "registry_worker_queue")
    assert {k: v for k, v in app.conf.beat_schedule.items() if k in native} == native
    assert app.conf.beat_schedule[republish.SCHEDULE_KEY] == {
        "task": republish.TASK_NAME, "schedule": republish.SCHEDULE_SECONDS,
        "options": {"queue": "registry_worker_queue"}}
    assert len(app.conf.beat_schedule) == 2


def test_install_registers_the_task_once_in_the_worker(monkeypatch):
    registered = []

    class App:
        def task(self, name):
            def decorate(fn):
                registered.append(name)
                return fn
            return decorate

    engine = types.ModuleType("openg2p_registry_celery_worker.engine")
    engine.Engine = types.SimpleNamespace(construct_async_db_datasource=lambda: "postgresql+asyncpg://x")
    monkeypatch.setitem(sys.modules, "openg2p_registry_celery_worker", types.ModuleType("openg2p_registry_celery_worker"))
    monkeypatch.setitem(sys.modules, "openg2p_registry_celery_worker.engine", engine)
    monkeypatch.setitem(sys.modules, "openg2p_registry_celery_worker.app", types.SimpleNamespace(celery_app=App()))
    monkeypatch.delitem(sys.modules, "openg2p_registry_celery_beat.app", raising=False)
    module = _load()
    for _ in range(3):
        module.install()
    assert registered == [module.TASK_NAME]


def test_install_does_nothing_outside_celery(monkeypatch):
    monkeypatch.delitem(sys.modules, "openg2p_registry_celery_worker.app", raising=False)
    monkeypatch.delitem(sys.modules, "openg2p_registry_celery_beat.app", raising=False)
    _load().install()


class _Session:
    def __init__(self):
        self.commits, self.rollbacks = 0, 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


class _Queries:
    def __init__(self, ids):
        self.ids = ids

    async def pending(self, session):
        return list(self.ids)

    async def definition(self, session):
        return "farmer-definition"

    async def farmer(self, session, irid):
        return types.SimpleNamespace(internal_record_id=irid, functional_record_id=f"FR-{int(irid[2:]):010d}",
                                     last_approved_by="Nina Patel", last_approved_at="2026-11-11 07:07:57")


def _run(coro):
    import asyncio

    return asyncio.run(coro)


def test_republish_fans_out_each_farmer_from_its_live_row_with_the_republish_source_id():
    calls, session = [], _Session()

    async def fanout(definition, row, session_, **kwargs):
        calls.append((definition, row.internal_record_id, kwargs))

    done = _run(republish._republish(lambda: session, fanout, _Queries(["f-1", "f-2"])))
    assert done == 2 and session.commits == 2 and session.rollbacks == 0
    assert [(d, irid, k["change_request_id"]) for d, irid, k in calls] == [
        ("farmer-definition", "f-1", "republish-fr-id:f-1"), ("farmer-definition", "f-2", "republish-fr-id:f-2")]
    kwargs = calls[0][2]
    assert "intake_form_submission_id" not in kwargs
    assert kwargs["changed_by"] == republish.CHANGED_BY
    assert (kwargs["approved_by"], kwargs["approved_at"]) == ("Nina Patel", "2026-11-11 07:07:57")


def test_a_failing_farmer_rolls_back_alone():
    session = _Session()

    async def fanout(definition, row, session_, **kwargs):
        if row.internal_record_id == "f-1":
            raise TypeError("Object of type Decimal is not JSON serializable")

    done = _run(republish._republish(lambda: session, fanout, _Queries(["f-1", "f-2"])))
    assert done == 1 and session.commits == 1 and session.rollbacks == 1


def test_republish_uses_the_json_safe_fanout_by_default(monkeypatch):
    calls, session = [], _Session()

    async def fanout_outgest_rows_json(*args, **kwargs):
        calls.append(kwargs)

    stub = types.ModuleType("openg2p_registry_farmer_extension.register_domain.services.outgest_json")
    stub.fanout_outgest_rows_json = fanout_outgest_rows_json
    monkeypatch.setitem(sys.modules, stub.__name__, stub)
    assert republish.json_safe_fanout() is fanout_outgest_rows_json
    assert _run(republish._republish(lambda: session, queries=_Queries(["f-1"]))) == 1
    assert len(calls) == 1


def test_the_republish_never_calls_the_native_fanout_directly():
    source = (EXTENSION / "fr_id_republish.py").read_text(encoding="utf-8")
    assert "g2p_outgest_fanout_service" not in source
    assert "fanout_outgest_rows_json" in source


def test_skips_legacy_farmer_id_even_with_a_placeholder_snapshot():
    db = _db()
    _farmer(db, "f-1", "FR-000000000001")
    _snapshot(db, f"intake-1:{REGISTER}:f-1", "f-1", "TEMP-abc")
    assert _pending(db) == []


def test_republish_rechecks_the_id_loaded_after_selection():
    session = _Session()

    class Queries(_Queries):
        async def farmer(self, session, irid):
            row = await super().farmer(session, irid)
            row.functional_record_id = "FR-000000000001"
            return row

    async def fanout(*args, **kwargs):
        pytest.fail("The malformed Farmer ID reached fan-out")

    assert _run(republish._republish(lambda: session, fanout, Queries(["f-1"]))) == 0
    assert session.commits == session.rollbacks == 0
