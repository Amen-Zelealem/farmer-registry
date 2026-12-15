import importlib.util
import sys
from pathlib import Path

import pytest


@pytest.fixture
def id_scheme(monkeypatch):
    seeding = Path(__file__).resolve().parents[2] / "performance-testing" / "seeding"
    config_spec = importlib.util.spec_from_file_location("config", seeding / "config.py")
    config = importlib.util.module_from_spec(config_spec)
    config_spec.loader.exec_module(config)
    monkeypatch.setitem(sys.modules, "config", config)
    spec = importlib.util.spec_from_file_location("id_scheme", seeding / "id_scheme.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_farmer_ids_preserve_leading_zeroes(id_scheme):
    assert id_scheme.assign_functional_id("Farmer") == "FR-0000000001"
    assert id_scheme.assign_functional_id("Household") == "HH-000000001"


def test_last_ten_digit_farmer_id(id_scheme):
    id_scheme._counters["Farmer"] = 9_999_999_998
    assert id_scheme.assign_functional_id("Farmer") == "FR-9999999999"


@pytest.mark.parametrize("counter", [9_999_999_999, 99_999_999_999])
def test_farmer_id_overflow_does_not_advance_the_counter(id_scheme, counter):
    id_scheme._counters["Farmer"] = counter
    with pytest.raises(OverflowError, match="limited to 10 digits"):
        id_scheme.assign_functional_id("Farmer")
    assert id_scheme._counters["Farmer"] == counter
