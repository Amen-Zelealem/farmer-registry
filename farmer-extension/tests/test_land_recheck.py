"""The worker's NRLAIS lookup of every land with a Land ID and no answer: what is saved, and what is asked again later."""
import asyncio

import pytest
from openg2p_registry_farmer_extension.external_integrations.nrlais import recheck as land_recheck
from openg2p_registry_farmer_extension.external_integrations.nrlais.lookup import Land

ENV = {'OAN_LAND_LOOKUP_ENABLED': 'true'}
FOUND = {'nrlais_status': 'valid', 'land_size': 1250, 'unit': 'SQUARE_METER'}


def land(n):
    return Land(f'L{n}', f'F{n}', f'AM/DD/64/20/658/{n}', f'APP-{n}', None)


@pytest.fixture(autouse=True)
def fresh():
    land_recheck._waiting.clear()
    yield
    land_recheck._waiting.clear()


class FakeDb:
    def __init__(self, due, form='S1', fail=None):
        self._due, self.form, self.fail = due, form, fail
        self.skips, self.saved = [], []

    async def due(self, session, limit, skip):
        self.skips.append(sorted(skip))
        return [item for item in self._due if item.internal_record_id not in skip][:limit]

    async def save(self, session, item, fields):
        if self.fail:
            raise self.fail
        self.saved.append((item.internal_record_id, fields))
        return self.form


class FakeSession:
    def __init__(self):
        self.commits = self.rollbacks = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def run(db, ask, env=ENV, now=1000.0):
    return asyncio.run(land_recheck._recheck(FakeSession, env=env, db=db, ask=ask, clock=lambda: now))


def test_off_unless_enabled():
    db = FakeDb([land(1)])
    assert run(db, lambda item: FOUND, env={}) == 0
    assert db.skips == [] and db.saved == []


def test_an_answer_is_saved_on_the_form():
    db = FakeDb([land(1), land(2)])
    assert run(db, lambda item: FOUND) == 2
    assert db.saved == [('L1', FOUND), ('L2', FOUND)]
    assert land_recheck._waiting == {}


def test_a_not_found_answer_is_saved_too():
    db = FakeDb([land(1)])
    assert run(db, lambda item: {'nrlais_status': 'not_found'}) == 1
    assert db.saved == [('L1', {'nrlais_status': 'not_found'})]


def test_no_answer_waits_and_doubles_the_delay():
    db = FakeDb([land(1)])
    assert run(db, lambda item: None, now=1000.0) == 0
    assert land_recheck._waiting['L1'] == (1000.0 + land_recheck.RETRY_SECONDS, land_recheck.RETRY_SECONDS)
    # Not asked again before its time.
    asked = []
    run(db, lambda item: asked.append(item) or None, now=1001.0)
    assert asked == [] and db.skips[-1] == ['L1']
    # Asked again after it, and the next delay is twice as long.
    later = 1000.0 + land_recheck.RETRY_SECONDS
    run(db, lambda item: None, now=later)
    assert land_recheck._waiting['L1'][1] == 2 * land_recheck.RETRY_SECONDS


def test_the_delay_is_capped():
    land_recheck._waiting['L1'] = (0.0, land_recheck.RETRY_MAX_SECONDS)
    run(FakeDb([land(1)]), lambda item: None, now=10.0)
    assert land_recheck._waiting['L1'] == (10.0 + land_recheck.RETRY_MAX_SECONDS, land_recheck.RETRY_MAX_SECONDS)


def test_a_failed_save_waits_and_the_batch_goes_on():
    class Refused(Exception):
        message = 'NRLAIS message: these lands were just approved'

    db = FakeDb([land(1), land(2)], fail=Refused())
    assert run(db, lambda item: FOUND) == 0
    assert set(land_recheck._waiting) == {'L1', 'L2'}


def test_a_failing_lookup_does_not_stop_the_batch():
    def ask(item):
        if item.internal_record_id == 'L1':
            raise RuntimeError('boom')
        return FOUND

    db = FakeDb([land(1), land(2)])
    assert run(db, ask) == 1
    assert db.saved == [('L2', FOUND)] and 'L1' in land_recheck._waiting


def test_a_land_approved_meanwhile_is_left_to_the_land_service():
    db = FakeDb([land(1)], form=None)
    assert run(db, lambda item: FOUND) == 0
    assert db.saved == [('L1', FOUND)] and land_recheck._waiting == {}


def test_the_answer_is_saved_on_the_form_only(monkeypatch):
    from openg2p_registry_farmer_extension.external_integrations.nrlais import ingest as nrlais_ingest

    calls = []

    async def save_on_form(change, session):
        calls.append(change)
        return 'S1'

    async def no_change_request(*args, **kwargs):
        raise AssertionError('the recheck opens no change request')

    monkeypatch.setattr(nrlais_ingest.NrlaisIngestService, '_save_on_form', staticmethod(save_on_form))
    monkeypatch.setattr(nrlais_ingest.NrlaisIngestService, '_create_change_request', staticmethod(no_change_request))
    assert asyncio.run(land_recheck._Db().save('session', land(1), FOUND)) == 'S1'
    (change,) = calls
    assert (change.farmer_internal_record_id, change.section_id) == ('F1', 'farmer_lands')
    assert change.rows == [{'internal_record_id': 'L1', 'edit_action': 'UPDATE', **FOUND}]


def test_a_success_forgets_the_earlier_delay():
    land_recheck._waiting['L1'] = (0.0, 600.0)
    run(FakeDb([land(1)]), lambda item: FOUND, now=10.0)
    assert land_recheck._waiting == {}


def test_due_takes_form_lands_with_a_land_id_and_no_answer_and_never_the_register():
    sql = " ".join(land_recheck.DUE_SQL.split())
    # Drafts and submitted forms alike, submitted first; a land needs no size or unit.
    assert "land_size" not in sql and "FROM g2p_intake_form_lands" in sql
    assert "FROM g2p_register_lands l" not in sql and "NOT EXISTS (SELECT 1 FROM g2p_register_lands r" in sql
    assert "COALESCE(btrim(l.nrlais_status), '') = ''" in sql and "COALESCE(btrim(l.land_id), '') <> ''" in sql
    assert "s.approval_status = 'PENDING'" in sql and "ORDER BY s.draft_status = 'FINAL' DESC" in sql
    assert ':skip' in sql


def test_schedule_is_added_beside_others():
    class Conf:
        beat_schedule = {'other': {}}

    class App:
        conf = Conf()

    land_recheck.add_schedule(App, 'q1')
    assert App.conf.beat_schedule['other'] == {}
    assert App.conf.beat_schedule[land_recheck.SCHEDULE_KEY] == {
        'task': land_recheck.TASK_NAME, 'schedule': land_recheck.SCHEDULE_SECONDS, 'options': {'queue': 'q1'}}
