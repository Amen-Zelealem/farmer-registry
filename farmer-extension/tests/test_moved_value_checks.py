"""Limits and formats that only the section metadata states: household counts,
land size and the farmer's email (register-metadata/g2p_register_sections.sql),
applied by widget_rules.py. The checks run on the seeded metadata, so removing
a setting there fails here.

The tests of the domain services need the registry platform, so they run inside
the staff API image and are skipped elsewhere."""

import asyncio
import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

SERVICES = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension/register_domain/services"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SERVICES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


widget_rules, domain_bounds = _load("widget_rules"), _load("domain_bounds")

REGISTERS = {row["register_mnemonic"]: row["register_id"] for row in definitions.rows("g2p_register_definitions")}
RULES = widget_rules.collect_rules(
    [(row["section_register_id"], row["section_ui_schema"]) for row in definitions.sections().values()])

LOWEST = {
    "size_of_group": 1,
    "number_of_male_members": 0,
    "number_of_female_members": 0,
    "number_of_children": 0,
    "number_of_elderly_members": 0,
}


def _problems(register, record):
    return widget_rules.check_record(record, RULES[REGISTERS[register]], {})


@pytest.mark.parametrize("field, lowest", LOWEST.items())
def test_every_household_count_widget_states_its_lowest_value(field, lowest):
    """The browser applies only the widget it shows, so each one carries it."""
    found = [widget for row in definitions.sections().values()
             for widget in definitions.widgets(row["section_ui_schema"])
             if str(widget.get("widget-data-path", "")).endswith("." + field) and widget.get("widget") == "number"]
    assert found
    assert all((widget.get("widget-data-validation") or {}).get("min") == lowest for widget in found)


@pytest.mark.parametrize("field, lowest", LOWEST.items())
def test_a_household_count_below_its_lowest_value_is_refused(field, lowest):
    for value in (lowest - 1, str(lowest - 1), "abc", 1.5):
        assert _problems("Household", {field: value}), value
    assert _problems("Household", {field: lowest}) == []
    assert _problems("Household", {field: None}) == []


@pytest.mark.parametrize("value", [0, -1, "0", "abc"])
def test_a_land_size_that_is_not_above_zero_is_refused(value):
    assert _problems("Land", {"land_size": value})


def test_a_land_size_above_zero_is_accepted():
    # A row's other required columns are not the point here.
    for value in ("0.01", None):
        assert not [problem for problem in _problems("Land", {"land_size": value}) if "size" in problem.lower()]


def _address(length):
    return "a" * (length - len("@example.org")) + "@example.org"


@pytest.mark.parametrize("value", ["abebe", "a@b", "a b@example.org", "@example.org", "a@@example.org", _address(255)])
def test_a_bad_email_is_refused(value):
    assert _problems("Farmer", {"email": value})


def test_a_good_or_empty_email_is_accepted():
    for value in ("abebe@example.org", _address(254), "", None):
        assert _problems("Farmer", {"email": value}) == [], value


def test_a_date_of_acquisition_in_the_future_is_refused():
    say = widget_rules._Say({})
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert domain_bounds.check_domain_bounds([{"year_of_acquisition": tomorrow}], "Land", {}, say)
    assert domain_bounds.check_domain_bounds([{"year_of_acquisition": date.today().isoformat()}], "Land", {}, say) == []


# --- Through the domain services, the way every source is checked --------------


@pytest.fixture
def services(monkeypatch):
    pytest.importorskip("openg2p_registry_core")
    from openg2p_registry_farmer_extension.register_domain import services as extension

    async def rules():
        return RULES, REGISTERS, {}

    async def coded(*args, **kwargs):
        return []

    monkeypatch.setattr(extension, "_load", rules)
    monkeypatch.setattr(extension, "coded_value_problems", coded)
    return extension


def _refusal(service, record):
    from openg2p_registry_core.errors import G2PRegistryException

    with pytest.raises(G2PRegistryException) as error:
        asyncio.run(service.validate_domain_attributes([record]))
    return error.value.message


@pytest.mark.parametrize("register, record, label", [
    ("Household", {"size_of_group": 0, "number_of_male_members": 0, "number_of_female_members": 0}, "Size of group"),
    ("Household", {"size_of_group": 2, "number_of_male_members": -1, "number_of_female_members": 0},
     "male members"),
    ("Household", {"size_of_group": 2, "number_of_male_members": 1, "number_of_female_members": 1,
                   "number_of_children": -1}, "Number of children"),
    ("Land", {"land_size": 0}, "Land size"),
    ("Land", {"year_of_acquisition": "2999-01-01"}, "acquisition"),
    ("Farmer", {"email": "abebe@"}, "Email"),
])
def test_the_domain_service_refuses(services, register, record, label):
    service = getattr(services, f"G2PRegisterDomainService{register}")()
    assert label.lower() in _refusal(service, dict(record)).lower().replace("_", " ")
