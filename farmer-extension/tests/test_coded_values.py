"""Tests for the Master Data values refused on the server (coded_values.py):
every register's coded fields against their lists, the location id, and
"Has national ID" answered Yes with no Fayda ID. The module has no framework
imports at load time, so these run without the registry installed:

    uv run --no-project --with pytest pytest farmer-extension/tests/test_coded_values.py
"""

import asyncio
import importlib.util
from pathlib import Path

import pytest

_SERVICES = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension/register_domain/services"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _SERVICES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


widget_rules = _load("widget_rules")
coded_values = _load("coded_values")

SAY = widget_rules._Say({})
LISTS = {
    "GENDER": {"MALE": "Male", "FEMALE": "Female"},
    "LANGUAGE": {"AMHARIC": "Amharic", "AFAAN_OROMO": "Afaan Oromo"},
    "MARITAL_STATUS": {"SINGLE": "Single", "MARRIED": "Married"},
}


@pytest.fixture(autouse=True)
def _clean_cache():
    coded_values._cache.clear()
    coded_values._down_until = 0.0


# --- gender, language, marital status ------------------------------------------


def test_codes_on_their_lists_are_accepted():
    record = {"gender": "FEMALE", "language_spoken": "AMHARIC", "marital_status": "MARRIED"}
    assert coded_values.choice_problems(record, SAY, LISTS) == []


def test_blank_and_absent_values_are_not_judged():
    assert coded_values.choice_problems({"gender": "", "language_spoken": None}, SAY, LISTS) == []


def test_an_unknown_gender_names_the_field_and_the_choices():
    assert coded_values.choice_problems({"gender": "XYZ"}, SAY, LISTS) == ["Gender: choose one of Male, Female."]


def test_an_unknown_language_and_marital_status_are_each_refused():
    problems = coded_values.choice_problems({"language_spoken": "KLINGON", "marital_status": "??"}, SAY, LISTS)
    assert problems == [
        "Farmer's language: choose one of Amharic, Afaan Oromo.",
        "Marital status: choose one of Single, Married.",
    ]


def test_the_label_follows_the_translation():
    say = widget_rules._Say({"gender": "Sex"})
    assert coded_values.choice_problems({"gender": "XYZ"}, say, LISTS) == ["Sex: choose one of Male, Female."]


def test_a_list_that_could_not_be_read_is_not_judged():
    assert coded_values.choice_problems({"gender": "XYZ"}, SAY, {}) == []


class _Client:
    def __init__(self, rows=None, fail=False, geo=None):
        self.rows, self.fail, self.geo, self.calls = rows or [], fail, geo, 0

    async def _post(self, path, payload=None, pagination=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError("Master Data is down")
        return {"attribute_values": [r for r in self.rows if r["attribute_id"] == payload["attribute_id"]]}

    async def _load_geo_index(self):
        if self.fail:
            raise RuntimeError("Master Data is down")
        return self.geo or {}


def _rows():
    return [{"attribute_id": a, "value_code": c, "value_display": t} for a, d in LISTS.items() for c, t in d.items()]


def test_the_lists_are_read_from_master_data_with_their_display_text(monkeypatch):
    client = _Client(rows=_rows())
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    problems = asyncio.run(coded_values.coded_value_problems([{"gender": "XYZ"}, {"gender": "MALE"}], SAY))
    assert problems == ["Gender: choose one of Male, Female."]
    asyncio.run(coded_values.coded_value_problems([{"gender": "XYZ"}], SAY))
    assert client.calls == 1  # cached


def test_master_data_down_does_not_block_a_save(monkeypatch, caplog):
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(fail=True))
    with caplog.at_level("WARNING", logger="oan-coded-values"):
        problems = asyncio.run(coded_values.coded_value_problems(
            [{"gender": "XYZ", "geo_lowest_level_value_id": "ET99"}], SAY))
    assert problems == []
    assert "Master Data could not be read" in caplog.text


# --- Has national ID without a Fayda ID ---------------------------------------


def test_has_national_id_with_a_fayda_id_is_accepted():
    assert coded_values.fayda_problem({"has_national_id": True, "foundational_id": "123456789012"}, SAY) is None
    assert coded_values.fayda_problem({"has_national_id": False, "foundational_id": ""}, SAY) is None


@pytest.mark.parametrize("record", [
    {"has_national_id": True, "foundational_id": ""},
    {"has_national_id": "true", "foundational_id": None},
    {"has_national_id": True},
])
def test_has_national_id_without_a_fayda_id_is_refused(record):
    assert coded_values.fayda_problem(record, SAY) == (
        "Has a Fayda Alias Number: answered Yes, but no Fayda Alias Number (FAN) is entered. Enter the Fayda Alias Number (FAN), or answer No.")


def test_a_fin_counts_as_the_national_id():
    """The Fayda ID takes the FAN only; a record that came with a FIN (ODK, file import, partner) is not refused."""
    assert coded_values.fayda_problem({"has_national_id": True, "foundational_id": "", "fin": "123456789012"}, SAY) is None


def test_the_fin_is_12_digits_or_empty():
    assert coded_values.fin_problem({"fin": "123456789012"}, SAY) is None
    assert coded_values.fin_problem({"fin": ""}, SAY) is None and coded_values.fin_problem({}, SAY) is None
    assert coded_values.fin_problem({"fin": "1234567890123456"}, SAY) == 'FIN: "1234567890123456" is not a FIN. A FIN is 12 digits.'


@pytest.mark.parametrize("register", ["Farmer", "HouseholdMember"])
def test_a_wrong_fin_is_refused_for_farmers_and_members(register, monkeypatch):
    async def no_master_data(records, say, register="Farmer"):
        return []
    monkeypatch.setattr(coded_values, "stored_value_problems", no_master_data)
    problems = asyncio.run(coded_values.coded_value_problems([{"fin": "12345"}], SAY, register))
    assert problems == ['FIN: "12345" is not a FIN. A FIN is 12 digits.']


def test_a_partial_update_that_does_not_carry_the_fayda_id_is_not_judged():
    assert coded_values.fayda_problem({"internal_record_id": "f-1", "has_national_id": True}, SAY) is None


def test_fayda_required_can_be_skipped_while_other_checks_still_run(monkeypatch):
    async def no_master_data(records, say, register="Farmer"):
        return []

    monkeypatch.setattr(coded_values, "stored_value_problems", no_master_data)
    records = [{"has_national_id": True, "foundational_id": ""}, {"fin": "12345"}]
    # Farmer registration (default) refuses both the missing Fayda ID and the bad FIN.
    default_problems = asyncio.run(coded_values.coded_value_problems(records, SAY))
    assert len(default_problems) == 2
    assert any("Has a Fayda Alias Number" in p for p in default_problems)
    assert any("FIN:" in p for p in default_problems)
    # Data migration form skips the missing Fayda ID but still checks the FIN format.
    relaxed_problems = asyncio.run(coded_values.coded_value_problems(records, SAY, require_fayda=False))
    assert len(relaxed_problems) == 1 and "FIN:" in relaxed_problems[0]


# --- location ------------------------------------------------------------------


def test_a_location_master_data_knows_is_accepted():
    assert coded_values.location_problem({"geo_lowest_level_value_id": "ET04010101"}, SAY, {"ET04010101"}) is None
    assert coded_values.location_problem({"geo_lowest_level_value_id": ""}, SAY, {"ET04010101"}) is None


def test_an_unknown_kebele_id_is_refused_with_the_fix():
    assert coded_values.location_problem({"geo_lowest_level_value_id": "ET99999999"}, SAY, {"ET04010101"}) == (
        "Location: the place chosen is not in the Master Data list. Choose the region, zone, woreda and kebele again.")


def test_the_location_is_not_judged_when_master_data_has_no_list():
    assert coded_values.location_problem({"geo_lowest_level_value_id": "ET99999999"}, SAY, None) is None


def test_the_unknown_kebele_is_refused_end_to_end(monkeypatch):
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(geo={"ET04010101": {}}))
    problems = asyncio.run(coded_values.coded_value_problems(
        [{"geo_lowest_level_value_id": "ET04010101"}, {"geo_lowest_level_value_id": "ET99999999"}], SAY))
    assert len(problems) == 1 and problems[0].startswith("Location:")


# --- Master Data slow or down ---------------------------------------------------


def test_the_first_failure_stops_the_other_reads_and_is_remembered(monkeypatch):
    client = _Client(fail=True)
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    record = {"gender": "XYZ", "language_spoken": "??", "marital_status": "??"}
    assert asyncio.run(coded_values.coded_value_problems([record], SAY)) == []
    assert client.calls == 1  # not one call per list
    assert asyncio.run(coded_values.coded_value_problems([record], SAY)) == []
    assert client.calls == 1  # the next save does not wait again


def test_a_read_that_takes_too_long_is_given_up(monkeypatch):
    class Slow(_Client):
        async def _post(self, *args, **kwargs):
            self.calls += 1
            await asyncio.sleep(5)

        async def _load_geo_index(self):
            await asyncio.sleep(5)

    client = Slow()
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    monkeypatch.setattr(coded_values, "READ_SECONDS", 0.05)
    problems = asyncio.run(coded_values.coded_value_problems(
        [{"gender": "XYZ", "geo_lowest_level_value_id": "ET99"}], SAY))
    assert problems == [] and client.calls == 1


def test_master_data_is_read_again_once_the_failure_has_aged(monkeypatch):
    client = _Client(rows=_rows())
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    coded_values._down_until = 1e12
    assert asyncio.run(coded_values.coded_value_problems([{"gender": "XYZ"}], SAY)) == []
    coded_values._down_until = 0.0
    assert asyncio.run(coded_values.coded_value_problems([{"gender": "XYZ"}], SAY)) == [
        "Gender: choose one of Male, Female."]


def test_a_long_list_is_cut_after_ten_choices():
    lists = {"LANGUAGE": {f"L{n}": f"Language {n}" for n in range(1, 14)}}
    (problem,) = coded_values.choice_problems({"language_spoken": "??"}, SAY, lists)
    assert problem.startswith("Farmer's language: choose one of Language 1, Language 2,")
    assert problem.endswith("Language 10 and 3 more.")


# Submit does not skip the Master Data check (master_data_unchecked).
def test_values_count_as_unchecked_when_a_list_cannot_be_read(monkeypatch):
    async def lists(attributes):
        return {"GENDER": LISTS["GENDER"]}

    async def locations():
        return {"ET01"}

    monkeypatch.setattr(coded_values, "master_data_lists", lists)
    monkeypatch.setattr(coded_values, "known_location_ids", locations)
    assert asyncio.run(coded_values.master_data_unchecked([{"gender": "MALE"}])) is False
    assert asyncio.run(coded_values.master_data_unchecked([{"gender": "MALE", "marital_status": "SINGLE"}])) is True


def test_a_location_counts_as_unchecked_when_the_geography_cannot_be_read(monkeypatch):
    async def locations():
        return None

    monkeypatch.setattr(coded_values, "known_location_ids", locations)
    assert asyncio.run(coded_values.master_data_unchecked([{"geo_lowest_level_value_id": "ET01"}])) is True
    assert asyncio.run(coded_values.master_data_unchecked([{}])) is False


# --- the other registers' coded fields --------------------------------------------

LAND = {"LAND_SIZE_UNIT": {"HECTARE": "Hectare", "ACRE": "Acre"},
        "FARMING_TYPE": {"crop_farming": "Crop farming", "mixed_farming": "Mixed farming"}}


def test_a_register_s_fields_are_checked_against_their_own_lists(monkeypatch):
    rows = [{"attribute_id": a, "value_code": c, "value_display": t} for a, d in LAND.items() for c, t in d.items()]
    client = _Client(rows=rows)
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    record = {"unit": "FURLONG", "farming_type": "crop_farming"}
    assert asyncio.run(coded_values.coded_value_problems([record], SAY, "Land")) == [
        "Unit: choose one of Hectare, Acre."]
    assert asyncio.run(coded_values.coded_value_problems([{"unit": "HECTARE"}], SAY, "Land")) == []


def test_current_land_use_is_not_checked_so_wording_from_gen_1_is_kept(monkeypatch):
    rows = [{"attribute_id": "CURRENT_LAND_USE", "value_code": "AGRICULTURAL", "value_display": "Agricultural"},
            {"attribute_id": "LAND_SIZE_UNIT", "value_code": "HECTARE", "value_display": "Hectare"}]
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(rows=rows))
    # a value Gen 1 production holds that the list does not have
    assert asyncio.run(coded_values.coded_value_problems(
        [{"current_land_use": "Rain fed annual crops", "unit": "HECTARE"}], SAY, "Land")) == []
    assert asyncio.run(coded_values.master_data_unchecked([{"current_land_use": "Built up area"}], "Land")) is False
    # the Land's other coded fields are still checked
    assert asyncio.run(coded_values.coded_value_problems(
        [{"current_land_use": "Rain fed annual crops", "unit": "FURLONG"}], SAY, "Land")) == [
        "Unit: choose one of Hectare."]


def test_a_code_master_data_adds_is_accepted_without_a_code_change(monkeypatch):
    rows = [{"attribute_id": "EDUCATION_LEVEL", "value_code": c, "value_display": c} for c in ("basic", "phd")]
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(rows=rows))
    assert asyncio.run(coded_values.coded_value_problems([{"education_level": "phd"}], SAY)) == []


def test_only_the_farmer_is_asked_for_a_location_and_a_fayda_id(monkeypatch):
    client = _Client(geo={"ET01": {}})
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    record = {"geo_lowest_level_value_id": "ET99", "has_national_id": True, "foundational_id": ""}
    assert asyncio.run(coded_values.coded_value_problems([record], SAY, "Land")) == []
    assert len(asyncio.run(coded_values.coded_value_problems([record], SAY, "Farmer"))) == 2


def test_a_register_with_no_coded_fields_is_not_judged(monkeypatch):
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(fail=True))
    assert asyncio.run(coded_values.coded_value_problems([{"unit": "??"}], SAY, "FarmInputs")) == []
    assert asyncio.run(coded_values.master_data_unchecked([{"unit": "??"}], "FarmInputs")) is False


def test_a_member_s_relationship_counts_as_unchecked_when_its_list_cannot_be_read(monkeypatch):
    async def lists(attributes):
        return {}

    monkeypatch.setattr(coded_values, "master_data_lists", lists)
    record = {"relationship_to_the_head": "Son"}
    assert asyncio.run(coded_values.master_data_unchecked([record], "HouseholdMember")) is True
    assert asyncio.run(coded_values.master_data_unchecked([record], "Farmer")) is False


# --- an empty or malformed answer from Master Data is not a list to check against --------


class _Answer(_Client):
    def __init__(self, answer, geo=None):
        super().__init__(geo=geo)
        self.answer = answer

    async def _post(self, path, payload=None, pagination=None):
        self.calls += 1
        return self.answer


FULL_PAGE = {"attribute_values": [{"value_code": f"C{n}"} for n in range(1000)]}


@pytest.mark.parametrize("answer", [{"attribute_values": []}, {}, None, "error", {"attribute_values": "x"},
                                    {"attribute_values": [{"value_display": "No code"}, 7]},
                                    # mixed validity: one good row does not make the list usable
                                    {"attribute_values": [{"value_code": "MALE"}, {"value_display": "No code"}]},
                                    {"attribute_values": [{"value_code": "MALE"}, 7]},
                                    {"attribute_values": [{"value_code": "MALE"}, {"value_code": " "}]},
                                    # a full page may continue on the next one
                                    FULL_PAGE])
def test_an_empty_or_malformed_list_is_unchecked_and_not_cached(monkeypatch, answer):
    client = _Answer(answer, geo={"ET01": {}})
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    record = {"gender": "XYZ"}
    assert asyncio.run(coded_values.coded_value_problems([record], SAY)) == []  # a save is not blocked
    assert asyncio.run(coded_values.master_data_unchecked([record])) is True    # Submit waits
    assert "GENDER" not in coded_values._cache


@pytest.mark.parametrize("geo", [{}, [], None, "error",
                                 # malformed, though not empty
                                 ["ET01", "ET02"], {"ET01": {}, "": {}}, {"ET01": {}, 5: {}}, {"ET01": "unit"},
                                 {"ET01", "ET02"}])
def test_an_empty_or_malformed_geography_is_unchecked(monkeypatch, geo):
    client = _Answer({"attribute_values": []}, geo=geo)
    client.geo = geo
    monkeypatch.setattr(coded_values, "_client", lambda: client)

    async def index():
        return geo

    client._load_geo_index = index
    assert asyncio.run(coded_values.known_location_ids()) is None
    assert asyncio.run(coded_values.master_data_unchecked([{"geo_lowest_level_value_id": "ET01"}])) is True


def test_stored_values_are_checked_again_after_an_outage(monkeypatch):
    record = {"gender": "XYZ", "geo_lowest_level_value_id": "ET99"}
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(fail=True))
    assert asyncio.run(coded_values.stored_value_problems([record], SAY)) == []   # outage: skipped
    coded_values._down_until = 0.0
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(rows=_rows(), geo={"ET01": {}}))
    problems = asyncio.run(coded_values.stored_value_problems([record], SAY))      # recovered
    assert problems[0] == "Gender: choose one of Male, Female." and len(problems) == 2



def test_one_read_decides_both_what_is_wrong_and_what_is_unchecked(monkeypatch):
    """An empty first answer then a good one: the single read says unchecked, judges
    nothing, and Master Data is not read a second time within the check."""
    class Recovering(_Client):
        async def _post(self, path, payload=None, pagination=None):
            self.calls += 1
            return {"attribute_values": [] if self.calls == 1 else [{"value_code": "MALE"}]}

    client = Recovering(geo={"ET01": {}})
    monkeypatch.setattr(coded_values, "_client", lambda: client)
    record = {"gender": "XYZ", "geo_lowest_level_value_id": "ET99"}
    problems, unchecked = asyncio.run(coded_values.stored_value_check([record], SAY))
    assert unchecked is True and client.calls == 1
    # The gender list was not read, so gender is not judged; the location (read) is.
    assert len(problems) == 1 and problems[0].startswith("Location:")


def test_a_complete_read_judges_and_is_not_unchecked(monkeypatch):
    monkeypatch.setattr(coded_values, "_client", lambda: _Client(rows=_rows(), geo={"ET01": {}}))
    problems, unchecked = asyncio.run(coded_values.stored_value_check(
        [{"gender": "XYZ", "geo_lowest_level_value_id": "ET01"}], SAY))
    assert unchecked is False and problems == ["Gender: choose one of Male, Female."]
