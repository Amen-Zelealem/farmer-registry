"""The farmer's plot count and mobile number on every save (refresh_farmer in
services/derivations.py). They need the registry platform, so they run inside
the staff API image and are skipped elsewhere."""

import asyncio
from datetime import date, datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_farmer_extension.register_domain.services import derivations


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def scalars(self):
        return self


class _Session:
    """The farmer, then its active land rows, then its active phone rows."""

    def __init__(self, farmer, lands, phones):
        self.farmer, self.results = farmer, [_Result(lands), _Result(phones)]

    async def get(self, model, key):
        return self.farmer

    async def execute(self, statement):
        return self.results.pop(0)


def _farmer(**values):
    values = {"registration_date": None, "last_approved_at": None, "created_at": None, **values}
    return SimpleNamespace(internal_record_id="f-1", phone_numbers=None, has_personal_phone=None, **values)


def _phone(kind, own=None):
    return SimpleNamespace(phone_type=kind, phone_e164=None, phone_number="911000001", is_own_phone=own)


@pytest.mark.parametrize("phones, expected", [
    ([("OTHER", True)], True),                    # the staff's answer on the row wins
    ([("PRIMARY", False)], False),
    ([("OTHER", False), ("SECONDARY", True)], True),
    ([("PRIMARY", None)], True),                  # a row saved before it was asked: its type
    ([("SECONDARY", None)], True),
    ([("OTHER", None)], False),                   # an "other" number is someone else's
])
def test_has_personal_phone_follows_the_own_phone_rows(phones, expected):
    farmer = _farmer()
    rows = [_phone(kind, own) for kind, own in phones]
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], rows), "f-1"))
    assert farmer.has_personal_phone is expected


def test_no_phone_row_keeps_the_farmers_answer():
    farmer = _farmer()
    farmer.has_personal_phone = False
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], []), "f-1"))
    assert farmer.has_personal_phone is False


def test_changing_a_phone_row_changes_the_approved_farmer_value():
    farmer = _farmer()
    phone = _phone("PRIMARY", True)
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], [phone]), "f-1"))
    assert farmer.has_personal_phone is True

    phone.is_own_phone = False
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], [phone]), "f-1"))
    assert farmer.has_personal_phone is False


def test_plots_and_mobile_number_follow_the_rows():
    farmer = _farmer()
    phones = [SimpleNamespace(phone_type="MOBILE", phone_e164="+251911000001", phone_number="911000001"),
              SimpleNamespace(phone_type="OTHER", phone_e164=None, phone_number="911000002")]
    lands = [("OWNER", 2, "HECTARE"), ("TENANT", None, None)]
    asyncio.run(derivations.refresh_farmer(_Session(farmer, lands, phones), "f-1"))
    assert farmer.total_plots == 2
    assert farmer.total_land_area == 2
    assert farmer.primary_phone_number == "+251911000001"


def test_a_farmer_without_rows_keeps_its_partner_phone_list():
    farmer = _farmer()
    farmer.phone_numbers = [{"type": "mobile", "number": "+251911000003", "is_primary": True}]
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], []), "f-1"))
    assert farmer.total_plots == 0
    assert farmer.primary_phone_number == "+251911000003"


def test_registration_date_is_the_day_of_approval():
    farmer = _farmer(last_approved_at=datetime(2026, 11, 17, 6, 6), created_at=datetime(2026, 11, 10, 9, 0))
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], []), "f-1"))
    assert farmer.registration_date == date(2026, 11, 17)


def test_registration_date_falls_back_to_the_creation_day():
    farmer = _farmer(created_at=datetime(2026, 11, 10, 9, 0))
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], []), "f-1"))
    assert farmer.registration_date == date(2026, 11, 10)


def test_a_later_approval_never_moves_the_registration_date():
    farmer = _farmer(registration_date=date(2026, 10, 30), last_approved_at=datetime(2026, 11, 17, 6, 6))
    asyncio.run(derivations.refresh_farmer(_Session(farmer, [], []), "f-1"))
    assert farmer.registration_date == date(2026, 10, 30)


@pytest.mark.parametrize("record, refused", [
    ({"first_name": "Almaz", "birth_date": "1990-01-01", "estimated_age": None}, False),
    ({"first_name": "Almaz", "birth_date": None, "estimated_age": 34}, False),
    ({"first_name": "Almaz", "birth_date": "", "estimated_age": 0}, False),     # an infant
    ({"first_name": "Almaz", "birth_date": "", "estimated_age": None}, True),
    ({"first_name": "Almaz", "is_head": True}, False),                        # a partial update
    ({"first_name": "Almaz", "birth_date": None, "estimated_age": None, "edit_action": "DELETE"}, False),
])
def test_a_member_needs_a_birth_date_or_an_age(record, refused):
    problems = derivations.birth_date_or_age_problems(record)
    assert bool(problems) is refused
    if refused:
        assert problems == ["Household member Almaz: enter the birth date or, if it is not known, the estimated age."]
