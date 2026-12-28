"""Server-side switches for the Farmer registration (data migration) form.

Covers the on_migration_form switches across household, phone row, member
relationship, table-column required rules, and the Fayda ID rule, the phone list
derivation for number-less rows, and the flag lifecycle in save and validate
(including reset after a failure). Each relaxed case is paired with a Farmer
registration case that still refuses. They need the registry platform, so they
run inside the staff API image and are skipped elsewhere."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.schemas.intake_form import ValidateIntakeFormSubmissionData
from openg2p_registry_farmer_extension.register_domain import services as extension
from openg2p_registry_farmer_extension.register_domain.services import (
    coded_values,
    derivations,
    household_intake as hi,
    migration_form as mf,
)
from openg2p_registry_farmer_extension.register_domain.services.farmer_phone import (
    FarmerPhoneService,
)
from openg2p_registry_farmer_extension.register_domain.services.g2p_register_domain_service_household import (
    G2PRegisterDomainServiceHousehold,
)
from openg2p_registry_farmer_extension.register_domain.services.g2p_register_domain_service_household_member import (
    G2PRegisterDomainServiceHouseholdMember,
)

REGISTRATION_FORM_ID = "a1a4d25a-1cd4-4356-abac-8782382649"
GENDERS = {"GENDER": {"MALE": "Male", "FEMALE": "Female"}}


def _run(coroutine):
    return asyncio.run(coroutine)


def _refused(coroutine) -> str:
    with pytest.raises(G2PRegistryException) as error:
        _run(coroutine)
    return error.value.message


@contextmanager
def _migration_flag(on: bool):
    token = mf.on_migration_form.set(on)
    try:
        yield
    finally:
        mf.on_migration_form.reset(token)


# --- Household switch and partial-value checks --------------------------------


def test_household_blank_is_accepted_on_migration_and_refused_on_registration():
    service = G2PRegisterDomainServiceHousehold()
    record = {"size_of_group": None, "number_of_male_members": None, "number_of_female_members": None}
    with _migration_flag(True):
        _run(service.validate_domain_attributes([record]))
    message = _refused(service.validate_domain_attributes([record]))
    assert "Required household fields missing" in message


@pytest.mark.parametrize("record", [
    {"size_of_group": 3, "number_of_male_members": None, "number_of_female_members": None},
    {"size_of_group": None, "number_of_male_members": 2, "number_of_female_members": None},
    {"size_of_group": None, "number_of_male_members": None, "number_of_female_members": 1},
    {"size_of_group": 4, "number_of_male_members": 2, "number_of_female_members": 2,
     "number_of_children": 1, "number_of_elderly_members": 1},
])
def test_household_valid_partial_or_complete_values_accepted_on_migration(record):
    service = G2PRegisterDomainServiceHousehold()
    with _migration_flag(True):
        _run(service.validate_domain_attributes([record]))


def test_household_partial_values_still_refused_on_registration():
    service = G2PRegisterDomainServiceHousehold()
    message = _refused(service.validate_domain_attributes(
        [{"size_of_group": 3, "number_of_male_members": None, "number_of_female_members": None}]))
    assert "Required household fields missing" in message


@pytest.mark.parametrize("record, expected", [
    ({"size_of_group": 0, "number_of_male_members": None, "number_of_female_members": None},
     "size_of_group must be at least 1"),
    ({"size_of_group": -2, "number_of_male_members": None, "number_of_female_members": None},
     "size_of_group must not be negative"),
    ({"size_of_group": None, "number_of_male_members": -1, "number_of_female_members": None},
     "number_of_male_members must not be negative"),
    ({"size_of_group": None, "number_of_male_members": None, "number_of_female_members": "abc"},
     "number_of_female_members must be a whole number"),
    ({"size_of_group": 2, "number_of_male_members": None, "number_of_female_members": None,
      "number_of_children": 3},
     "number_of_children must be between 0 and size_of_group"),
    ({"size_of_group": 2, "number_of_male_members": None, "number_of_female_members": None,
      "number_of_elderly_members": 3},
     "number_of_elderly_members must be between 0 and size_of_group"),
    ({"size_of_group": None, "number_of_male_members": None, "number_of_female_members": None,
      "number_of_children": -1},
     "number_of_children must be between 0 and size_of_group"),
    ({"size_of_group": None, "number_of_male_members": None, "number_of_female_members": None,
      "number_of_elderly_members": -1},
     "number_of_elderly_members must be between 0 and size_of_group"),
    ({"size_of_group": 3, "number_of_male_members": 2, "number_of_female_members": 2},
     "number_of_male_members + number_of_female_members must not exceed size_of_group"),
])
def test_household_invalid_given_values_are_refused_on_migration(record, expected):
    service = G2PRegisterDomainServiceHousehold()
    with _migration_flag(True):
        assert expected in _refused(service.validate_domain_attributes([record]))


def test_household_invalid_complete_values_are_refused_on_registration():
    service = G2PRegisterDomainServiceHousehold()
    assert "size_of_group must be at least 1" in _refused(service.validate_domain_attributes(
        [{"size_of_group": 0, "number_of_male_members": 0, "number_of_female_members": 0}]))
    assert "must not exceed size_of_group" in _refused(service.validate_domain_attributes(
        [{"size_of_group": 3, "number_of_male_members": 2, "number_of_female_members": 2}]))


# --- Phone-row switch and refresh_farmer derivation ---------------------------


def test_blank_phone_row_accepted_on_migration_and_refused_on_registration():
    service = FarmerPhoneService()
    with _migration_flag(True):
        _run(service.validate_domain_attributes([{"phone_number": "", "is_primary": False}]))
    assert "a row has no number" in _refused(
        service.validate_domain_attributes([{"phone_number": "", "is_primary": False}]))


def test_blank_phone_primary_flag_is_counted_in_primary_check():
    service = FarmerPhoneService()
    rows = [{"phone_number": "", "is_primary": True}, {"phone_number": "0912345678", "is_primary": True}]
    with _migration_flag(True):
        assert "more than one number is marked primary" in _refused(service.validate_domain_attributes(rows))
    # On Farmer registration the blank row itself is refused before the primary summary check.
    assert "a row has no number" in _refused(service.validate_domain_attributes(rows))


def test_blank_phone_row_ticked_primary_alone_is_accepted_on_migration():
    service = FarmerPhoneService()
    rows = [{"phone_number": "", "is_primary": True}, {"phone_number": "0912345678", "is_primary": False}]
    with _migration_flag(True):
        _run(service.validate_domain_attributes(rows))


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def scalars(self):
        return self


class _Session:
    def __init__(self, farmer, lands, phones):
        self.farmer, self.results = farmer, [_Result(lands), _Result(phones)]

    async def get(self, model, key):
        return self.farmer

    async def execute(self, statement):
        return self.results.pop(0)


def test_refresh_farmer_skips_numberless_phone_rows_and_keeps_real_number_primary():
    farmer = SimpleNamespace(
        internal_record_id="f-1", phone_numbers=None, has_personal_phone=None,
        primary_phone_number=None, registration_date=None, last_approved_at=None, created_at=None,
    )
    # Ordered by is_primary desc: the blank row ticked primary arrives first.
    phones = [
        SimpleNamespace(phone_type="PRIMARY", phone_e164=None, phone_number="", is_primary=True, is_own_phone=False),
        SimpleNamespace(phone_type="SECONDARY", phone_e164="+251911000001", phone_number="911000001",
                        is_primary=False, is_own_phone=True),
    ]
    _run(derivations.refresh_farmer(_Session(farmer, [], phones), "f-1"))
    assert farmer.phone_numbers == [{"type": "secondary", "number": "+251911000001", "is_primary": True}]
    assert farmer.primary_phone_number == "+251911000001"


def test_refresh_farmer_with_only_numberless_rows_leaves_phone_list_empty():
    farmer = SimpleNamespace(
        internal_record_id="f-1", phone_numbers=[{"type": "mobile", "number": "+251911000009", "is_primary": True}],
        has_personal_phone=None, primary_phone_number=None,
        registration_date=None, last_approved_at=None, created_at=None,
    )
    phones = [
        SimpleNamespace(phone_type="PRIMARY", phone_e164=None, phone_number="", is_primary=True, is_own_phone=False),
    ]
    _run(derivations.refresh_farmer(_Session(farmer, [], phones), "f-1"))
    assert farmer.phone_numbers == []
    assert farmer.primary_phone_number is None


# --- Member-relationship switch -----------------------------------------------


def test_member_blank_relationship_accepted_on_migration_and_refused_on_registration():
    service = G2PRegisterDomainServiceHouseholdMember()
    member = {"first_name": "Almaz", "gender": "FEMALE", "is_head": False, "relationship_to_the_head": None}
    with _migration_flag(True):
        _run(service.validate_domain_attributes([member]))
    assert "relationship_to_the_head is required" in _refused(service.validate_domain_attributes([member]))


def test_member_reserved_head_relationship_still_refused_on_migration():
    service = G2PRegisterDomainServiceHouseholdMember()
    member = {"first_name": "Almaz", "gender": "FEMALE", "is_head": False, "relationship_to_the_head": "Head"}
    with _migration_flag(True):
        assert "reserved for the head" in _refused(service.validate_domain_attributes([member]))


# --- Table-column required removal and Fayda switch in WidgetRuleValidation ---


def _patch_rules(monkeypatch, rules, lists=None):
    lists = lists or GENDERS

    class Client:
        async def _post(self, path, payload=None, pagination=None):
            return {"attribute_values": [
                {"attribute_id": a, "value_code": c, "value_display": t}
                for a, d in lists.items() for c, t in d.items() if a == payload["attribute_id"]]}

        async def _load_geo_index(self):
            return {}

    async def load():
        return rules, {"Land": "reg-land", "Farmer": "reg-farmer", "Household": "reg-hh",
                       "FarmerPhone": "reg-phone", "HouseholdMember": "reg-member"}, {}

    coded_values._cache.clear()
    coded_values._down_until = 0.0
    monkeypatch.setattr(coded_values, "_client", lambda: Client())
    monkeypatch.setattr(extension, "_load", load)


def test_table_column_required_rule_skipped_on_migration_and_refused_on_registration(monkeypatch):
    _patch_rules(monkeypatch, {
        "reg-land": {
            "land_ownership_type": {"required": True, "label": "Land ownership type"},
            "land_size": {"min": 0, "label": "Land size"},
        },
    })
    service = extension.G2PRegisterDomainServiceLand()
    with _migration_flag(True):
        _run(service.validate_domain_attributes([{"land_ownership_type": None, "land_size": 1}]))
        # Non-required rules still run on the migration form.
        assert "Land size" in _refused(
            service.validate_domain_attributes([{"land_ownership_type": None, "land_size": -1}]))
    assert "Land ownership type" in _refused(
        service.validate_domain_attributes([{"land_ownership_type": None, "land_size": 1}]))


def test_farmer_has_fayda_without_id_accepted_on_migration_and_refused_on_registration(monkeypatch):
    _patch_rules(monkeypatch, {})
    service = extension.G2PRegisterDomainServiceFarmer()
    record = {"first_name": "Abebe", "last_name": "Kebede", "has_national_id": True, "foundational_id": ""}
    with _migration_flag(True):
        _run(service.validate_domain_attributes([record]))
        # Unknown coded values are still refused on the migration form.
        assert "Gender: choose one of Male, Female." == _refused(
            service.validate_domain_attributes([{**record, "gender": "XYZ"}]))
    assert "Has a Fayda Alias Number: answered Yes, but no Fayda Alias Number (FAN) is entered." in _refused(
        service.validate_domain_attributes([record]))


# --- Flag lifecycle in save and validate --------------------------------------


def _intake_service(monkeypatch):
    service = object.__new__(hi.HouseholdCheckedIntakeFormDataService)

    async def no_messages():
        return {}

    monkeypatch.setattr(service, "_messages", no_messages, raising=False)
    return service


@pytest.mark.parametrize("form_id, expected", [
    (mf.MIGRATION_FORM_ID, True),
    (REGISTRATION_FORM_ID, False),
])
def test_save_sets_migration_flag_from_form_id_and_resets_after(monkeypatch, form_id, expected):
    service = _intake_service(monkeypatch)
    seen = []

    async def section(section_id, session):
        return SimpleNamespace(section_mnemonic="personal")

    async def passthrough(session, created_by):
        return created_by

    async def platform_save(self, *args, **kwargs):
        seen.append(mf.on_migration_form.get())
        return SimpleNamespace(submission_id="s-1")

    monkeypatch.setattr(service, "_get_section_or_error", section, raising=False)
    monkeypatch.setattr("openg2p_registry_farmer_extension.ingestion_pipeline.actor.ingest_actor", passthrough)
    monkeypatch.setattr(hi.RequiredFieldsMixin, "save_intake_form_submission_with_session", platform_save)
    assert mf.on_migration_form.get() is False
    _run(service.save_intake_form_submission_with_session("s-1", "sec", [{}], "reg", form_id, "reg", "alex", None))
    assert seen == [expected]
    assert mf.on_migration_form.get() is False


@pytest.mark.parametrize("exc", [
    RuntimeError("boom"),
    G2PRegistryException(code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1], message="bad"),
])
def test_save_resets_migration_flag_after_failure(monkeypatch, exc):
    service = _intake_service(monkeypatch)
    seen = []

    async def section(section_id, session):
        return SimpleNamespace(section_mnemonic="personal")

    async def passthrough(session, created_by):
        return created_by

    async def failing_save(self, *args, **kwargs):
        seen.append(mf.on_migration_form.get())
        raise exc

    monkeypatch.setattr(service, "_get_section_or_error", section, raising=False)
    monkeypatch.setattr("openg2p_registry_farmer_extension.ingestion_pipeline.actor.ingest_actor", passthrough)
    monkeypatch.setattr(hi.RequiredFieldsMixin, "save_intake_form_submission_with_session", failing_save)
    with pytest.raises(type(exc)):
        _run(service.save_intake_form_submission_with_session(
            "s-1", "sec", [{}], "reg", mf.MIGRATION_FORM_ID, "reg", "alex", None))
    assert seen == [True]
    assert mf.on_migration_form.get() is False


@pytest.mark.parametrize("form_id, expected_valid", [
    (mf.MIGRATION_FORM_ID, True),
    (REGISTRATION_FORM_ID, False),
])
def test_validate_sets_migration_flag_so_blank_migration_rows_pass_and_registration_fails(
    monkeypatch, form_id, expected_valid,
):
    _patch_rules(monkeypatch, {
        "reg-land": {"land_ownership_type": {"required": True, "label": "Land ownership type"}},
    })
    service = _intake_service(monkeypatch)
    submission = SimpleNamespace(submission_id="s-1", register_id="reg-farmer", form_id=form_id)
    seen_flags = []

    async def get_submission(submission_id, session):
        return submission

    async def get_definition(register_id, session):
        return SimpleNamespace(register_mnemonic="Farmer")

    async def no_required(sub, session):
        return []

    async def no_farmer_issues(submission_id, session, submission=None, required=None):
        return None

    async def platform_validate(self, submission_id, session):
        # Mirrors core intake_form_data_service.py:970 running validate_domain_attributes on stored rows.
        from openg2p_registry_core.schemas.intake_form import IntakeSubmissionValidationIssue

        seen_flags.append(mf.on_migration_form.get())
        issues = []
        checks = [
            (extension.G2PRegisterDomainServiceHousehold(),
             [{"size_of_group": None, "number_of_male_members": None, "number_of_female_members": None}]),
            (extension.G2PRegisterDomainServiceFarmerPhone(),
             [{"phone_number": ""}]),
            (extension.G2PRegisterDomainServiceHouseholdMember(),
             [{"first_name": "Almaz", "gender": "FEMALE", "is_head": False, "relationship_to_the_head": None}]),
            (extension.G2PRegisterDomainServiceLand(),
             [{"land_ownership_type": None}]),
            (extension.G2PRegisterDomainServiceFarmer(),
             [{"first_name": "Abebe", "last_name": "Kebede", "has_national_id": True, "foundational_id": ""}]),
        ]
        for domain_service, rows in checks:
            try:
                await domain_service.validate_domain_attributes(rows)
            except G2PRegistryException as exc:
                issues.append(IntakeSubmissionValidationIssue(code="DOMAIN_VALIDATION_ERROR", message=exc.message))
        return ValidateIntakeFormSubmissionData(
            submission_id=submission_id, is_valid=not issues, issues=issues)

    monkeypatch.setattr(service, "_get_submission_or_error", get_submission, raising=False)
    monkeypatch.setattr(service, "_get_register_definition", get_definition, raising=False)
    monkeypatch.setattr(service, "required_problems_for", no_required, raising=False)
    monkeypatch.setattr(hi, "check_farmer_submission", no_farmer_issues)
    monkeypatch.setattr(hi.DirectApprovalClosed, "validate_submission_for_approval_with_session",
                        platform_validate, raising=False)

    assert mf.on_migration_form.get() is False
    result = _run(service.validate_submission_for_approval_with_session("s-1", None))
    assert seen_flags == [expected_valid]
    assert mf.on_migration_form.get() is False
    assert result.is_valid is expected_valid
    if expected_valid:
        assert result.issues == []
    else:
        messages = "\n".join(i.message for i in result.issues)
        assert "Household: Size of Group, Number of Male Members, Number of Female Members are empty." in messages
        assert "a row has no number" in messages
        assert "Relationship to the head: missing for a member who is not the head." in messages
        assert "Land ownership type" in messages
        assert "Has a Fayda Alias Number" in messages


def test_validate_resets_migration_flag_after_failure(monkeypatch):
    service = _intake_service(monkeypatch)
    submission = SimpleNamespace(submission_id="s-1", register_id="reg-farmer", form_id=mf.MIGRATION_FORM_ID)
    seen_flags = []

    async def get_submission(submission_id, session):
        return submission

    async def failing_validate(self, submission_id, session):
        seen_flags.append(mf.on_migration_form.get())
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "_get_submission_or_error", get_submission, raising=False)
    monkeypatch.setattr(hi.DirectApprovalClosed, "validate_submission_for_approval_with_session",
                        failing_validate, raising=False)

    with pytest.raises(RuntimeError, match="boom"):
        _run(service.validate_submission_for_approval_with_session("s-1", None))
    assert seen_flags == [True]
    assert mf.on_migration_form.get() is False
