"""The recheck of a farmer whose Fayda ID changed: what is written, and what is left to the dedup service."""
import asyncio
import importlib.util
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'src/openg2p_registry_farmer_extension'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lookup = load('nidp_lookup', PKG / 'nidp_lookup.py')
message = load('nidp_message', PKG / 'ingestion_pipeline/nidp_message.py')
r = load('fayda_recheck', PKG / 'fayda_recheck.py')
r._lookup = lambda: lookup
r._message = lambda: message

REG = r.FARMER_REGISTER_ID
FIN, FAN, RID = '123456789012', '1234567890123456', '1' * 29
TODAY = date(2026, 12, 12)
ENV = {'OAN_NIDP_LOOKUP_ENABLED': 'true'}
DATA = {
    'fullName': [{'language': 'eng', 'value': 'Abebe Kebede Alemu'},
                 {'language': 'amh', 'value': 'አበበ ከበደ አለሙ'}],
    'gender': [{'language': 'eng', 'value': 'Male'}],
    'dateOfBirth': '1990/01/02', 'fan': FAN, 'photo': 'aGk=',
}


def entry(status='PROCESSED', data=DATA, message_='ok'):
    return {'id': FIN, 'status': status, 'message': message_, 'data': dict(data) if data else data}


def widget(field):
    return {'widget-id': field, 'widget-type': 'input', 'widget-readonly': False,
            'widget-data-path': f'{REG}.{field}'}


SECTIONS = [('farmer_personal_details', 'farmer_farmer_tab', {
    'section-editable': True,
    'panels': [{'panels': [{'widgets': [widget(f) for f in (
        'first_name', 'middle_name', 'last_name', 'gender', 'birth_date', 'foundational_id', 'has_national_id')]}]}],
})]
SAME = {'first_name': 'Abebe', 'middle_name': 'Kebede', 'last_name': 'Alemu', 'gender': 'Male',
        'birth_date': date(1990, 1, 2), 'foundational_id': FAN, 'has_national_id': True,
        'record_image_document_id': 'doc-1'}


def nobody(_fan):
    return None


def plan(kind, row, answer, problem='', holder=nobody):
    return r.plan(kind, {'internal_record_id': 'F1', **row}, answer, problem, TODAY, holder, SECTIONS)


def test_id_order_and_spaces():
    assert r.checked_id({'foundational_id': '1234 5678 9012 3456', 'fin': FIN}) == ('foundational_id', FAN)
    assert r.checked_id({'fin': FIN, 'rid': RID}) == ('fin', FIN)
    assert r.checked_id({'rid': RID}) == ('rid', RID)
    assert r.checked_id({}) == ('', '')


def test_no_id_clears_the_status():
    values, photo = plan('registered', {}, None)
    assert values['fayda_response'] is None and values['fayda_validated'] is None and photo is None


def test_bad_format_is_not_asked():
    values, _ = plan('pending', {'fin': '12345'}, None)
    assert (values['fayda_validated'], values['fayda_response']) == (False, lookup.BAD_FORMAT)


def test_no_answer_goes_to_the_service():
    values, _ = plan('pending', {'fin': FIN}, None, 'timeout')
    assert (values['fayda_validated'], values['fayda_response']) == (False, lookup.NIDP_ERROR)
    assert 'to be retried (timeout)' in values['enrichment_remark']


def test_rejected_goes_to_the_service():
    values, _ = plan('registered', {'fin': FIN}, entry('REJECTED', None, 'no such FIN'))
    assert values['fayda_validated'] is False and values['fin_status'] == 'invalid'
    assert values['enrichment_remark'].startswith('Fayda: invalid, to be retried')
    assert 'first_name' not in values


def test_pending_verified_takes_details_and_photo():
    values, photo = plan('pending', {'fin': FIN}, entry())
    assert values['fayda_validated'] is True and values['enrichment_remark'] == 'Fayda: verified'
    assert (values['first_name'], values['foundational_id'], values['fin']) == ('Abebe', FAN, FIN)
    assert photo['data'] == 'aGk='


def test_pending_keeps_its_photo():
    _, photo = plan('pending', {'fin': FIN, 'record_image_document_id': 'doc-1'}, entry())
    assert photo is None


def test_fan_held_by_another_farmer_is_a_duplicate():
    values, photo = plan('pending', {'fin': FIN}, entry(), holder=lambda fan: 'registered:F9')
    assert values['fayda_validated'] is False and photo is None
    assert 'duplicate' in values['enrichment_remark'] and 'first_name' not in values


def test_registered_with_same_details_gets_only_the_status():
    values, photo = plan('registered', {**SAME, 'fin': FIN}, entry())
    assert values['fayda_validated'] is True and photo is None
    assert set(values) <= message.STATUS_FIELDS


def test_registered_with_new_details_waits_for_the_service():
    values, photo = plan('registered', {**SAME, 'first_name': 'Old', 'fin': FIN}, entry())
    assert values['fayda_validated'] is False and photo is None
    assert 'dedup service' in values['enrichment_remark'] and set(values) <= message.STATUS_FIELDS


def test_registered_without_photo_waits_for_the_service():
    values, _ = plan('registered', {**SAME, 'record_image_document_id': None, 'fin': FIN}, entry())
    assert values['fayda_validated'] is False


def test_as_columns_keeps_existing_columns_and_parses_dates():
    out = r.as_columns({'birth_date': '1990-01-02', 'first_name_amharic': 'x', 'fayda_validated': True},
                       {'birth_date', 'birth_date_ec', 'fayda_validated'})
    assert out == {'birth_date': date(1990, 1, 2), 'birth_date_ec': None, 'fayda_validated': True}


class FakeDb:
    def __init__(self, due):
        self._due, self.written, self.held, self.skips, self.fail = due, [], {}, [], set()

    async def due(self, session, limit, skip):
        self.skips.append(sorted(skip))
        return [(kind, row) for kind, row in self._due if row['internal_record_id'] not in skip][:limit]

    async def sections(self, session):
        return SECTIONS

    async def holder(self, session, value, record, submission):
        return self.held.get(value)

    async def write(self, session, kind, row, values):
        if row['internal_record_id'] in self.fail:
            raise RuntimeError('database down')
        self.written.append((kind, row['internal_record_id'], values))
        return True


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        pass

    async def rollback(self):
        pass


def run(db, ask, env=ENV, clock=lambda: 1000.0):
    return asyncio.run(r._recheck(FakeSession, env=env, db=db, ask=ask,
                                  store=lambda photo, session: 'doc-new', today=TODAY, clock=clock))


@pytest.fixture(autouse=True)
def no_waiting():
    r._waiting.clear()
    yield
    r._waiting.clear()


def test_run_writes_each_farmer():
    db = FakeDb([('pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'}),
                 ('registered', {**SAME, 'internal_record_id': 'F1', 'fin': FIN})])
    assert run(db, lambda value: entry()) == 2
    pending, registered = db.written
    assert pending[2]['record_image_document_id'] == 'doc-new' and pending[2]['fayda_validated'] is True
    assert registered[2]['fayda_validated'] is True


def test_run_survives_nidp_down():
    def down(value):
        raise lookup._Unavailable('connection refused')
    db = FakeDb([('pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'})])
    assert run(db, down) == 1
    assert db.written[0][2]['fayda_response'] == lookup.NIDP_ERROR


def test_run_checks_the_answers_fan_holder():
    db = FakeDb([('pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'})])
    db.held[FAN] = 'pending:S9'
    run(db, lambda value: entry())
    assert 'duplicate' in db.written[0][2]['enrichment_remark']


def test_off_unless_enabled():
    db = FakeDb([('pending', {'internal_record_id': 'P1', 'fin': FIN})])
    assert run(db, lambda value: entry(), env={}) == 0 and db.written == []


def test_pending_takes_unchecked_intakes_with_an_id():
    # A staff-entered intake reaches approval without the arrival check: no Fayda status at all.
    assert r.PENDING_DUE in r.PENDING_SQL
    assert "f.fayda_response IS NULL" in r.PENDING_DUE and "f.foundational_id" in r.PENDING_DUE
    assert "IS NULL" not in r.REGISTERED_SQL


class RecordingSession:
    def __init__(self):
        self.sql = []

    async def execute(self, statement, params=None):
        self.sql.append(str(statement))
        return type('Result', (), {'rowcount': 1})()


def test_write_guard_takes_an_unchecked_pending_row_but_not_a_registered_one():
    db = r._Db()
    db._columns = {table: {'fayda_validated', 'fayda_response'} for table in r.TABLES.values()}
    session = RecordingSession()
    values = {'fayda_validated': True, 'fayda_response': 'PROCESSED'}
    asyncio.run(db.write(session, 'pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'},
                         values))
    asyncio.run(db.write(session, 'registered', {'internal_record_id': 'F1', 'fin': FIN}, values))
    pending, registered = session.sql
    assert "fayda_response IS NULL" in pending and "submission_id::text = :submission" in pending
    assert "fayda_response IS NULL" not in registered and "fayda_response = 'ID_CHANGED'" in registered


# --- Drafts: the status only; the details once submitted ---------------------------------------


def test_a_verified_draft_takes_the_status_only_and_waits_for_submission():
    values, photo = plan('pending', {'fin': FIN, 'oan_draft_status': 'DRAFT'}, entry())
    assert photo is None
    assert values['fayda_validated'] is True and values['enrichment_remark'] == r.DRAFT_REMARK
    assert set(values) <= set(lookup.STATUS_FIELDS)
    assert 'first_name' not in values and 'foundational_id' not in values


def test_a_draft_not_verified_takes_its_status_as_a_submitted_form_would():
    values, photo = plan('pending', {'fin': FIN, 'oan_draft_status': 'DRAFT'}, entry(status='REJECTED', data=None))
    assert photo is None and values['fayda_validated'] is False
    assert values['enrichment_remark'] != r.DRAFT_REMARK and set(values) <= set(lookup.STATUS_FIELDS)


def test_once_submitted_a_verified_draft_takes_its_details():
    values, photo = plan('pending', {'fin': FIN, 'oan_draft_status': 'FINAL',
                                     'enrichment_remark': r.DRAFT_REMARK}, entry())
    assert values['first_name'] == 'Abebe' and values['enrichment_remark'] == 'Fayda: verified'
    assert photo['data'] == 'aGk='


def test_due_takes_drafts_and_submitted_forms_whose_details_wait():
    sql = ' '.join(r.PENDING_SQL.split())
    assert "s.draft_status = 'FINAL' AND s.approval_status" not in sql  # drafts too
    assert r.SUBMITTED_DUE in r.PENDING_SQL and ':draft_remark' in r.SUBMITTED_DUE
    assert 's.draft_status AS oan_draft_status' in sql and "s.approval_status = 'PENDING'" in sql


def test_write_guard_takes_a_submitted_form_waiting_for_its_details():
    db = r._Db()
    db._columns = {table: {'fayda_validated', 'first_name'} for table in r.TABLES.values()}
    session = RecordingSession()
    asyncio.run(db.write(session, 'pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'},
                         {'first_name': 'Abebe'}))
    assert 'enrichment_remark = :draft_remark' in session.sql[0]


P1 = ('pending', {'internal_record_id': 'P1', 'fin': FIN, 'oan_submission_id': 'S1'})
P2 = ('pending', {'internal_record_id': 'P2', 'fin': FIN, 'oan_submission_id': 'S2'})


def test_a_farmer_not_saved_is_asked_again_after_a_growing_delay():
    db = FakeDb([P1, P2])
    db.fail.add('P1')
    assert run(db, lambda value: entry()) == 1
    assert r._waiting['P1'] == (1000.0 + r.RETRY_SECONDS, r.RETRY_SECONDS)
    asked = []
    run(db, lambda value: asked.append(value) or entry(), clock=lambda: 1010.0)
    assert db.skips[-1] == ['P1'] and len(asked) == 1  # P2 only
    run(db, lambda value: entry(), clock=lambda: 1000.0 + r.RETRY_SECONDS)
    assert r._waiting['P1'][1] == 2 * r.RETRY_SECONDS


def test_a_farmer_saved_leaves_the_waiting_list():
    db = FakeDb([P1])
    r._waiting['P1'] = (0.0, 600.0)
    assert run(db, lambda value: entry()) == 1 and r._waiting == {}


def test_no_answer_still_goes_to_the_dedup_service_and_does_not_wait():
    def down(value):
        raise lookup._Unavailable('timeout')
    db = FakeDb([P1])
    assert run(db, down) == 1
    assert db.written[0][2]['fayda_response'] == lookup.NIDP_ERROR and r._waiting == {}


def test_a_run_takes_no_new_farmer_after_its_time():
    times = iter([1000.0, 1000.0, 1000.0 + r.RUN_SECONDS])
    db = FakeDb([P1, P2])
    assert run(db, lambda value: entry(), clock=lambda: next(times, 9999.0)) == 1
    assert [w[1] for w in db.written] == ['P1'] and r._waiting == {}


def test_the_worker_asks_with_fewer_retries():
    assert r.worker_env(ENV)['OAN_NIDP_LOOKUP_MAX_RETRIES'] == str(r.WORKER_RETRIES)
    assert r.worker_env({**ENV, 'OAN_NIDP_LOOKUP_MAX_RETRIES': '0'})['OAN_NIDP_LOOKUP_MAX_RETRIES'] == '0'


def test_due_skips_the_farmers_waiting():
    assert ':skip' in r.PENDING_SQL and ':skip' in r.REGISTERED_SQL
