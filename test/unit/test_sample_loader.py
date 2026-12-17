"""The db-seed sample loader: Master Data's sample people plus the pack's farm facts, entered as farmer
intakes and approved at both stages by the sample approvers."""

import ast
import hashlib
import importlib.util
import itertools
import json
import sys
import types
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "docker/db-seed"
LOADER = ROOT / "docker/db-seed/load_sample_data.py"


@pytest.fixture(scope="module")
def loader():
    stubs = {"psycopg2": types.ModuleType("psycopg2")}
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location("farmer_sample_loader", LOADER)
        module = importlib.util.module_from_spec(spec)
        # The seed image copies the platform client next to the loader.
        with pytest.MonkeyPatch.context() as env:
            env.syspath_prepend(str(SEED))
            spec.loader.exec_module(module)
        yield module
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def test_loader_signs_in_like_the_portal_and_never_changes_keycloak():
    source = LOADER.read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    # No password grant, no Keycloak admin API, no direct register writes.
    for forbidden in ("grant_type", "KEYCLOAK_ADMIN", "admin-cli", "/admin/realms", "directAccessGrants",
                      "INSERT INTO", "UPDATE ", "DELETE FROM", "/approve_change_request"):
        assert forbidden not in code, forbidden
    for required in ("/auth/start_authentication_transaction", "kc-form-login", "/auth/callback",
                     "/intake-form-data/finalize_intake_form_submission", "/awe/submit_task_decision",
                     "/documents/upload_documents",
                     "INTAKE_SEED_APPROVER_1", "INTAKE_SEED_APPROVER_2", "INTAKE_SEED_PASSWORD"):
        assert required in code, required
    imported = {a.name.split(".")[0] for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.Import) for a in node.names}
    assert not imported & {"requests", "httpx", "keycloak"}
    client = (SEED / "mds_client.py").read_text(encoding="utf-8")
    assert client.count('"grant_type"') == 1 and '"grant_type": "client_credentials"' in client


def test_master_data_client_is_the_platforms_unchanged():
    digest = hashlib.sha256((SEED / "mds_client.py").read_bytes()).hexdigest()
    assert digest == "2ca03a9c4f40cceb91ad839b272335f47eabee3982685bdd20639dce6bc36c5b"
    dockerfile = (SEED / "Dockerfile").read_text(encoding="utf-8")
    assert "registry-platform docker/db-seed/mds_client.py at e7e6e269" in dockerfile
    assert "ARG OPENG2P_DATA_REPO=https://github.com/Centre-for-Open-Societal-Systems/openg2p-data.git" in dockerfile


CHAIN = [
    {"unit_id": "ET", "name": "Ethiopia", "level_id": "l0", "level_mnemonic": "country"},
    {"unit_id": "ET01", "name": "Tigray", "level_id": "l1", "level_mnemonic": "region"},
    {"unit_id": "ET0101", "name": "North Western", "level_id": "l2", "level_mnemonic": "zone"},
    {"unit_id": "ET010101", "name": "Tahtay Adiyabo", "level_id": "l3", "level_mnemonic": "woreda"},
    {"unit_id": "ET01010102", "name": "Badme", "level_id": "l4", "level_mnemonic": "kebele"},
]


def person(n, household, relationship, nid, gender="MALE", born="1984-08-06", **more):
    return {"individual_id": f"ETH-IND-{n:04d}", "household_id": household, "given_name": f"Given{n}",
            "fathers_name": f"Father{n}", "gender": gender, "relationship_to_head": relationship,
            "marital_status": "MARRIED", "education_level": "PRIMARY", "disability_status": "NO",
            "birth_date": born, "phone": "+251941923320", "national_id": nid, "geo_pcode": "ET01010102",
            "address_parts": {"house_number": "1145"}, "latitude": 14.4, "longitude": 37.7, "country": "ETH",
            **more}


PEOPLE = [person(1, "ETH-HH-001", "SELF", "502628318720"),
          person(2, "ETH-HH-001", "CHILD", "721996394985", gender="FEMALE", born="2015-01-01"),
          person(3, "ETH-HH-002", "SELF", "514082761996")]
HOUSEHOLDS = [{"household_id": "ETH-HH-001", "head_individual_id": "ETH-IND-0001", "geo_pcode": "ET01010102"},
              {"household_id": "ETH-HH-002", "head_individual_id": "ETH-IND-0003", "geo_pcode": "ET01010102"}]
FARMER = {"grandfathers_name": "Assefa", "language_spoken": "TIGRINYA", "identity_document_type": "FAYDA",
          "income_sources": ["SOI_CROP_PRODUCTION"], "phone_type": "PRIMARY", "is_farmer": True,
          "is_psnp_user": False}
FARMS = {
    "ETH-IND-0001": {
        "individual_id": "ETH-IND-0001", "farmer": FARMER,
        "lands": [{"land_ref": "L1", "land_size": 0.5, "unit": "HECTARE", "current_land_use": "AGRICULTURAL"},
                  {"land_ref": "L2", "land_size": 2, "unit": "TIMAD", "current_land_use": "GRAZING"}],
        "crops": [{"land_ref": "L1", "commodity": "CROP_TEFF", "season": "SEASON_MEHER"}],
        "livestock": [{"land_ref": "L2", "livestock_type": "LSTK_CATTLE", "head_count": 4}],
        "farm_inputs": [{"land_ref": "L1", "fertilizer_use": True}],
        "membership": {"is_primary_cooperative_member": True, "primary_cooperative_name": "Tsehay"},
    },
    "ETH-IND-0002": {"individual_id": "ETH-IND-0002", "farmer": {**FARMER, "grandfathers_name": "Tesfaye"}},
    "ETH-IND-0003": {"individual_id": "ETH-IND-0003", "farmer": {**FARMER, "grandfathers_name": "Kebede"}},
}
TODAY = date(2026, 10, 29)


def plan(loader, farms=FARMS):
    ids = (f"id-{n}" for n in itertools.count(1))
    return loader.plan(PEOPLE, HOUSEHOLDS, farms, loader.Geography(lambda pcode: CHAIN), TODAY,
                       new_id=lambda: next(ids))


def test_each_person_is_one_farmer_intake_heads_first_with_their_household(loader):
    intakes = plan(loader)
    assert [(i["individual_id"], i["is_head"], i["household"]) for i in intakes] == [
        ("ETH-IND-0001", True, "ETH-HH-001"), ("ETH-IND-0002", False, "ETH-HH-001"),
        ("ETH-IND-0003", True, "ETH-HH-002")]
    head, child = intakes[0], intakes[1]
    assert list(head["sections"]) == [s for s in loader.FARMER_SECTIONS if s in head["sections"]]
    assert set(loader.HOUSEHOLD_SECTIONS) <= set(head["sections"])
    assert not set(loader.HOUSEHOLD_SECTIONS) & set(child["sections"])
    household = head["sections"]["household_information"][0]
    assert household["internal_record_id"] == head["household_id"]
    assert (household["size_of_group"], household["number_of_children"], household["number_of_male_members"],
            household["number_of_female_members"]) == (2, 1, 1, 1)
    members = head["sections"]["household_household_household_member_section_02"]
    assert [(m["foundational_id"], m["is_head"], m.get("relationship_to_the_head")) for m in members] == [
        ("502628318720", True, None), ("721996394985", False, "CHILD")]
    assert all(m["link_internal_record_id"] == head["household_id"] for m in members)
    assert child["household_id"] is None and child["sections"]["farmer_household_lookup"] == [
        {"internal_record_id": child["farmer_id"], "is_household_head": False, "is_psnp_user": False,
         "relationship_to_head": "CHILD"}]


def test_the_farmer_sections_carry_the_person_and_their_farm(loader):
    head = plan(loader)[0]
    s, farmer_id = head["sections"], head["farmer_id"]
    person = s["farmer_personal_details"][0]
    assert {k: person[k] for k in ("internal_record_id", "first_name", "middle_name", "last_name", "language_spoken")} == {
        "internal_record_id": farmer_id, "first_name": "Given1", "middle_name": "Father1",
        "last_name": "Assefa", "language_spoken": "TIGRINYA"}
    assert "farmer_name" not in s
    assert s["farmer_identity"][0]["foundational_id"] == "502628318720"
    assert s["farmer_phones"][0]["phone_number"] == "0941923320"
    assert s["farmer_location"][0]["geo_code_hierarchy_json"]["hierarchy"][-1]["level_value_id"] == "ET01010102"
    assert all(r["link_internal_record_id"] == farmer_id and "land_ref" not in r for r in s["farmer_lands"])
    assert [r.get("area_in_hectare") for r in s["farmer_lands"]] == [0.5, None]
    # Crop, livestock and farm-input rows belong to the farmer, as the intake form requires.
    for section in ("farmer_crops_intake", "farmer_livestock_intake", "farmer_farm_inputs_intake"):
        assert s[section] and all(r["link_internal_record_id"] == farmer_id and "land_ref" not in r for r in s[section])
    assert s["farmer_membership"][0]["link_internal_record_id"] == farmer_id
    assert s["farmer_documents"] == [{"internal_record_id": farmer_id, "identity_document_type": "FAYDA"}]
    child = plan(loader)[1]["sections"]
    assert "farmer_lands" not in child and "farmer_membership" not in child


def test_farm_facts_for_someone_master_data_does_not_hold_fail(loader):
    with pytest.raises(RuntimeError, match="ETH-IND-0099"):
        plan(loader, {**FARMS, "ETH-IND-0099": {}})


def test_a_person_without_a_grandfathers_name_fails(loader):
    with pytest.raises(RuntimeError, match="ETH-IND-0002 has no grandfather's name"):
        plan(loader, {**FARMS, "ETH-IND-0002": {"farmer": {}}})


def test_a_location_master_data_does_not_hold_fails(loader):
    with pytest.raises(RuntimeError, match="geography"):
        loader.plan(PEOPLE, HOUSEHOLDS, FARMS, loader.Geography(lambda p: None), TODAY)


class FakeRegistry:
    def __init__(self, farmers=None, awaiting=None):
        self._farmers, self._awaiting = dict(farmers or {}), dict(awaiting or {})
        self.status, self.waited, self.pending = {}, [], []

    def farmers(self):
        return dict(self._farmers)

    def awaiting_approval(self):
        return dict(self._awaiting)

    def approval_status(self, submission_id):
        return self.status.get(submission_id)

    def wait_for(self, table, record_id, timeout):
        self.waited.append((table, record_id))


class FakeApprover:
    """An approver whose task list holds one open task at its stage for every pending intake."""

    def __init__(self, name, stage, registry, calls):
        self.username, self.stage, self.registry, self.calls = name, stage, registry, calls

    def post(self, path, payload):
        self.calls.append((self.username, path))
        if path == "/awe/list_my_tasks":
            return {"data": {"items": [{"id": f"task-{sid}-{self.stage}", "artifact_id": sid,
                                        "stage_order": self.stage} for sid in self.registry.pending]}}
        if path == "/awe/submit_task_decision":
            assert payload["current_stage"] == self.stage and payload["action"] == "approve"
            if self.stage == 2:
                self.registry.status[payload["artifact_id"]] = "APPROVED"
        return {}


def runner(loader, registry, calls):
    run = loader.Loader.__new__(loader.Loader)
    run.registry, run.approve_timeout, run.ingest_timeout = registry, 5, 5
    run.deadline = float("inf")
    run.approvers = [FakeApprover("alex.carter", 1, registry, calls), FakeApprover("nina.patel", 2, registry, calls)]
    return run


def run(loader, registry):
    calls, submitted = [], []
    loader_run = runner(loader, registry, calls)

    def submit(intake, household_id):
        sid = f"sub-{intake['individual_id']}"
        submitted.append((intake["individual_id"], household_id, sorted(intake["sections"])))
        registry.pending.append(sid)
        return sid

    loader_run.submit = submit
    return loader_run.run(plan(loader)), submitted, calls


def test_every_intake_is_approved_at_stage_1_then_stage_2_and_members_join_the_heads_household(loader):
    registry = FakeRegistry()
    done, submitted, calls = run(loader, registry)
    assert done == {"total": 3, "registered": 3, "resumed": 0, "skipped": 0, "failed": [], "not_tried": 0, "stopped": ""}
    assert loader.summary(done) == ("[load-sample-data] SUMMARY: OK, 3 of 3 sample farmers in the register "
                                    "(3 registered now, 0 waiting intakes approved, 0 already farmers); failed 0")
    (_, _, head_sections), (_, child_household, _), (_, other_household, _) = submitted
    assert child_household == "id-1" and other_household is None  # id-1: the household entered with ETH-IND-0001
    assert "household_information" in head_sections
    decisions = [c for c in calls if c[1] == "/awe/submit_task_decision"]
    assert decisions == [("alex.carter", "/awe/submit_task_decision"), ("nina.patel", "/awe/submit_task_decision")] * 3
    assert ("g2p_register_households", "id-1") in registry.waited


def test_a_rerun_skips_farmers_resumes_waiting_intakes_and_reuses_their_household(loader):
    registry = FakeRegistry(farmers={"502628318720": "registered-household"},
                            awaiting={"721996394985": ("sub-waiting", "farmer-waiting")})
    registry.pending = ["sub-waiting"]
    done, submitted, _ = run(loader, registry)
    assert (done["registered"], done["resumed"], done["skipped"], done["failed"]) == (1, 1, 1, [])
    assert [s[0] for s in submitted] == ["ETH-IND-0003"]
    assert ("g2p_register_farmers", "farmer-waiting") in registry.waited


def test_a_farmer_loaded_under_the_old_12_digit_number_is_not_registered_again(loader):
    """The pack's 16-digit FAN ends in the 12 digits earlier loads stored as the Fayda ID."""
    intakes = plan(loader)
    for intake in intakes:
        intake["foundational_id"] = "6000" + intake["foundational_id"]
    registry = FakeRegistry(farmers={"502628318720": "hh-1", "721996394985": "hh-1", "514082761996": "hh-2"})

    done = runner(loader, registry, []).run(intakes)

    assert (done["registered"], done["resumed"], done["skipped"], done["failed"]) == (0, 0, 3, [])


def test_a_head_whose_household_a_member_already_joined_does_not_enter_it_again(loader):
    registry = FakeRegistry(farmers={"721996394985": "registered-household"})
    _, submitted, _ = run(loader, registry)
    head = submitted[0]
    assert head[0] == "ETH-IND-0001" and head[1] == "registered-household"
    assert "household_information" not in head[2]


def test_a_member_whose_household_is_not_registered_is_not_entered(loader):
    registry = FakeRegistry()
    members_only = [i for i in plan(loader) if not i["is_head"]]
    done = runner(loader, registry, []).run(members_only)
    assert done["registered"] == 0 and len(done["failed"]) == len(members_only)
    assert "household ETH-HH-001 is not in the register" in done["failed"][0][1]


def test_one_stuck_intake_is_reported_and_the_rest_still_load(loader, capsys):
    registry = FakeRegistry(awaiting={"502628318720": ("sub-stuck", "farmer-stuck")})  # no task will ever open
    done, submitted, _ = run(loader, registry)
    # The stuck head's household never reaches the register, so its member is reported too; the
    # other household still loads.
    assert [who for who, _ in done["failed"]] == ["ETH-IND-0001", "ETH-IND-0002"]
    assert "no stage 1 task for alex.carter on intake sub-stuck" in done["failed"][0][1]
    assert done["registered"] == 1 and [s[0] for s in submitted] == ["ETH-IND-0003"]
    assert "ETH-IND-0001 Given1 Father1 Assefa: FAILED, going on with the rest" in capsys.readouterr().out
    line = loader.summary(done)
    assert line.startswith("[load-sample-data] SUMMARY: INCOMPLETE, 1 of 3 sample farmers in the register")
    assert "failed 2: ETH-IND-0001 (RuntimeError: no stage 1 task" in line


def test_a_stuck_heads_members_do_not_count_toward_the_stop_and_the_next_household_loads(loader, capsys):
    head, member, other_head = plan(loader)
    second_member = {**member, "individual_id": "ETH-IND-0009", "foundational_id": "999999999999",
                     "farmer_id": "farmer-9"}
    registry = FakeRegistry(awaiting={head["foundational_id"]: ("sub-stuck", "farmer-stuck")})  # no task ever opens
    loader_run = runner(loader, registry, [])
    submitted = []

    def submit(intake, household_id):
        submitted.append(intake["individual_id"])
        registry.pending.append(f"sub-{intake['individual_id']}")
        return f"sub-{intake['individual_id']}"

    loader_run.submit = submit
    done = loader_run.run([head, member, second_member, other_head])
    assert [who for who, _ in done["failed"]] == ["ETH-IND-0001", "ETH-IND-0002", "ETH-IND-0009"]
    assert done["failed"][1][1] == f"not tried: head ETH-IND-0001 of household {head['household']} failed"
    assert done["stopped"] == "" and done["not_tried"] == 0
    assert submitted == ["ETH-IND-0003"] and done["registered"] == 1
    assert "ETH-IND-0009 Given2 Father2 Tesfaye: not tried: head ETH-IND-0001" in capsys.readouterr().out


def test_no_sample_people_in_master_data_is_skipped_not_ok(loader, monkeypatch, capsys):
    monkeypatch.setattr(loader, "main", lambda: None)
    assert loader.run() == 0
    last = capsys.readouterr().out.splitlines()[-1]
    assert last.startswith("[load-sample-data] SUMMARY: SKIPPED, nothing loaded: Master Data holds no sample people")


def test_the_load_stops_after_three_failures_in_a_row(loader):
    registry = FakeRegistry()
    intakes = plan(loader) * 2  # six intakes
    loader_run = runner(loader, registry, [])

    def submit(intake, household_id):
        raise RuntimeError("staff API down")

    loader_run.submit = submit
    done = loader_run.run(intakes)
    # Heads 0001, 0003 and 0001 again fail on their own; member 0002 is reported because of its head
    # and does not count, so the stop comes after the fourth intake.
    assert [who for who, _ in done["failed"]] == ["ETH-IND-0001", "ETH-IND-0002", "ETH-IND-0003", "ETH-IND-0001"]
    assert done["not_tried"] == 2 and done["stopped"] == "3 failures in a row"
    assert loader.summary(done).endswith("; not tried 2 (3 failures in a row)")


def test_no_wait_goes_past_the_loads_time_budget(loader, monkeypatch):
    loader_run = runner(loader, FakeRegistry(), [])
    clock = [1000.0]
    monkeypatch.setattr(loader.time, "monotonic", lambda: clock[0])
    loader_run.deadline = 1000.0 + 120
    assert loader_run.remaining(300) == 120
    clock[0] = 1200.0
    assert loader_run.remaining(300) == 0
    done = loader_run.run(plan(loader), budget=0)
    assert done["not_tried"] == 3 and "time budget (0s)" in done["stopped"]


def test_the_summary_is_always_the_last_line(loader, monkeypatch, capsys):
    monkeypatch.setattr(loader, "main", lambda: {"total": 21, "registered": 0, "resumed": 0, "skipped": 0,
                                                 "failed": [], "not_tried": 0, "stopped": ""})
    assert loader.run() == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("[load-sample-data] SUMMARY: INCOMPLETE, 0 of 21")

    def main():
        raise RuntimeError("Keycloak refused the sign-in of alex.carter (200): Invalid username or password.")

    monkeypatch.setattr(loader, "main", main)
    assert loader.run() == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "[load-sample-data] SUMMARY: FAILED, nothing loaded by this run: RuntimeError: Keycloak refused the sign-in "
        "of alex.carter (200): Invalid username or password.")


class FakeSubmitter:
    username = "alex.carter"

    def __init__(self):
        self.saved, self.uploads, self.calls = [], [], []

    def upload_identity_document(self, name):
        return [{"document_id": f"doc-{name}", "label": "identity_document_1"}]

    def upload_photo(self, individual_id, image):
        self.uploads.append((individual_id, image))
        return [{"document_id": f"photo-{individual_id}", "label": "profile image"}]

    def post(self, path, payload):
        self.calls.append(path)
        if path.endswith("save_intake_form_submission"):
            self.saved.append(payload)
            return {"submission_id": "sub-1"}
        return {}


def submitting(loader, tmp_path, monkeypatch, with_photo=True):
    photos = tmp_path / "packs" / loader.PACK / "samples" / "photos"
    photos.mkdir(parents=True)
    if with_photo:
        (photos / "ETH-IND-0001.webp").write_bytes(b"RIFF....WEBPVP8 ")
    monkeypatch.setattr(loader, "OPENG2P_DATA_DIR", tmp_path)
    sections = {s: "register" for s in loader.FARMER_SECTIONS}
    run_ = loader.Loader.__new__(loader.Loader)
    run_.submitter, run_.form_id, run_.register_id, run_.section_registers = FakeSubmitter(), "form", "reg", sections
    return run_


def test_the_photo_travels_in_the_identity_section_the_form_has_no_photo_section(loader):
    for intake in plan(loader):
        assert "farmer_photo" not in intake["sections"]
    assert "farmer_photo" not in loader.FARMER_SECTIONS and loader.PHOTO_LABEL == "profile image"


def test_the_photo_is_uploaded_as_webp_and_saved_with_the_identity_before_finalize(loader, tmp_path, monkeypatch):
    run_ = submitting(loader, tmp_path, monkeypatch)
    intake = plan(loader)[0]
    assert run_.submit(intake, None) == "sub-1"
    assert run_.submitter.uploads == [("ETH-IND-0001", b"RIFF....WEBPVP8 ")]
    identity = [p for p in run_.submitter.saved if p["section_id"] == "farmer_identity"]
    assert len(identity) == 1
    assert identity[0]["section_payload"][0]["internal_record_id"] == intake["farmer_id"]
    assert identity[0]["section_payload"][0]["record_image_document_id"] == "photo-ETH-IND-0001"
    assert identity[0]["documents"] == [{"document_id": "photo-ETH-IND-0001", "label": "profile image"}]
    assert run_.submitter.calls[-1].endswith("finalize_intake_form_submission")


def test_a_person_without_a_photo_file_is_registered_without_one(loader, tmp_path, monkeypatch):
    run_ = submitting(loader, tmp_path, monkeypatch, with_photo=False)
    assert run_.submit(plan(loader)[0], None) == "sub-1"
    assert run_.submitter.uploads == []
    identity = [p for p in run_.submitter.saved if p["section_id"] == "farmer_identity"][0]
    assert "record_image_document_id" not in identity["section_payload"][0] and identity["documents"] == []
    assert run_.submitter.calls[-1].endswith("finalize_intake_form_submission")


def test_the_photo_upload_is_multipart_webp(loader):
    sent = []
    session = loader.StaffSession.__new__(loader.StaffSession)
    session._send = lambda path, body, ctype: sent.append((path, body, ctype)) or (
        200, {"response_body": {"response_payload": {"documents": [{"document_id": "d1"}]}}})
    assert session.upload_photo("ETH-IND-0001", b"IMG") == [{"document_id": "d1", "label": "profile image"}]
    path, body, ctype = sent[0]
    assert path == "/documents/upload_documents" and ctype.startswith("multipart/form-data; boundary=")
    assert b'name="documents"; filename="ETH-IND-0001.webp"' in body and b"Content-Type: image/webp" in body


def test_every_pack_sample_person_has_a_photo(loader):
    pack = loader.OPENG2P_DATA_DIR / "packs" / loader.PACK / "samples"
    if not (pack / "individuals.json").is_file():
        pytest.skip("the openg2p-data pack is not checked out here")
    people = json.loads((pack / "individuals.json").read_text(encoding="utf-8"))
    assert [p["individual_id"] for p in people if loader.photo_path(p["individual_id"]) is None] == []


def test_a_lands_year_of_acquisition_is_sent_as_a_date(loader):
    """The pack gives the year a land was acquired; the registry keeps a date (models/land.py), so the year
    becomes 1 January of that year and a land with none sends none."""
    farm = {"lands": [{"land_ref": "L1", "year_of_acquisition": 2003}, {"land_ref": "L2"}]}
    ids = (f"id-{n}" for n in itertools.count(1))
    lands = loader.farm_sections({"individual_id": "ETH-IND-0001"}, farm, "farmer-1", lambda: next(ids))["farmer_lands"]
    assert [land.get("year_of_acquisition") for land in lands] == ["2003-01-01", None]


def test_names_in_the_farmers_script_are_passed_and_empty_ones_skipped(loader):
    local = {"first_name_local": "በርሃኑ", "middle_name_local": "አበበ", "last_name_local": ""}
    farms = {**FARMS, "ETH-IND-0001": {**FARMS["ETH-IND-0001"], "farmer": {**FARMER, **local}}}
    person = plan(loader, farms)[0]["sections"]["farmer_personal_details"][0]
    assert person["first_name_local"] == "በርሃኑ" and person["middle_name_local"] == "አበበ"
    assert "last_name_local" not in person
    plain = plan(loader)[0]["sections"]["farmer_personal_details"][0]
    assert not any(key.endswith("_local") for key in plain)


def test_a_missing_master_data_setting_ends_the_load_without_failing_the_upgrade(loader, monkeypatch, capsys):
    for name in ("MDS_API_URL", "MDS_TOKEN_URL", "MDS_CLIENT_ID", "MDS_CLIENT_SECRET", "STAFF_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(loader.mds_client.MdsClient, "from_env", lambda **_: pytest.fail("Master Data called"))
    assert loader.run() == 0
    assert "SKIPPED, nothing loaded: MDS_API_URL is not set" in capsys.readouterr().err


def test_the_staff_client_secret_is_master_datas_secret(loader, monkeypatch):
    for name, value in (("MDS_API_URL", "http://mds"), ("MDS_TOKEN_URL", "http://kc/token"), ("MDS_CLIENT_ID", "farmer")):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MDS_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("STAFF_CLIENT_SECRET", "s3cret")
    seen = {}

    def from_env(**_):
        seen["secret"] = loader.os.environ["MDS_CLIENT_SECRET"]
        raise loader.mds_client.MdsError("CONFIG", "stop here")

    monkeypatch.setattr(loader.mds_client.MdsClient, "from_env", from_env)
    assert loader.run() == 0
    assert seen == {"secret": "s3cret"}


def test_a_master_data_refusal_is_reported_but_never_fails_the_upgrade(loader, monkeypatch, capsys):
    for name in ("MDS_API_URL", "MDS_TOKEN_URL", "MDS_CLIENT_ID", "MDS_CLIENT_SECRET"):
        monkeypatch.setenv(name, "set")

    def from_env(**_):
        raise loader.mds_client.MdsError("AUTH", "token refused")

    monkeypatch.setattr(loader.mds_client.MdsClient, "from_env", from_env)
    assert loader.run() == 0
    assert "[load-sample-data] FAILED, the upgrade goes on:" in capsys.readouterr().err


def test_any_other_error_is_reported_but_never_fails_the_upgrade(loader, monkeypatch, capsys):
    def main():
        raise RuntimeError("Keycloak refused the sign-in of alex.carter (200): Invalid username or password.")

    monkeypatch.setattr(loader, "main", main)
    assert loader.run() == 0
    err = capsys.readouterr().err
    assert ("[load-sample-data] FAILED, the upgrade goes on: RuntimeError: Keycloak refused the sign-in "
            "of alex.carter (200): Invalid username or password.") in err
    assert "Traceback" in err


def test_the_staff_portal_themes_login_error_is_read(loader):
    staff_portal = ('<div class="custom-message error">\n  Invalid username or password.</div>'
                    '<span class="input-error" aria-live="polite">Invalid username or password.</span>')
    assert loader.login_page_error(staff_portal) == "Invalid username or password."
    keycloak = '<span id="input-error" class="kc-feedback-text">Account is disabled, contact your administrator.</span>'
    assert loader.login_page_error(keycloak) == "Account is disabled, contact your administrator."
    assert loader.login_page_error('<form id="kc-form-login" class="login-form"></form>') == ""
    assert loader.login_page_error('<p class="terrors">x</p>') == ""
