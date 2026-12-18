import importlib.util
from datetime import date
from pathlib import Path

SERVICES = (
    Path(__file__).parents[1]
    / "src/openg2p_registry_farmer_extension/register_domain/services"
)


def load(name):
    spec = importlib.util.spec_from_file_location(name, SERVICES / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bounds, widgets = load("domain_bounds"), load("widget_rules")
say = widgets._Say(
    {"year_of_acquisition": "Year of Acquisition", "collected_date": "Count Date"}
)


def test_acquisition_date_today_and_past():
    assert (
        bounds.check_domain_bounds(
            [{"year_of_acquisition": "2026-10-25"}], "Land", {}, say, date(2026, 10, 25)
        )
        == []
    )
    assert (
        bounds.check_domain_bounds(
            [{"year_of_acquisition": "1900-01-01"}], "Land", {}, say, date(2026, 10, 25)
        )
        == []
    )


def test_acquisition_date_future():
    assert bounds.check_domain_bounds(
        [{"year_of_acquisition": "2026-10-26"}], "Land", {}, say, date(2026, 10, 25)
    ) == ["Year of Acquisition: the date is in the future. Choose today or an earlier date."]


def test_acquisition_date_malformed():
    assert bounds.check_domain_bounds(
        [{"year_of_acquisition": "bad"}], "Land", {}, say, date(2026, 10, 25)
    ) == ['Year of Acquisition: "bad" is not a date. Pick the date from the calendar (DD/MM/YYYY).']


def test_count_date_today_and_future():
    assert (
        bounds.check_domain_bounds(
            [{"collected_date": "2026-10-25"}], "Livestock", {}, say, date(2026, 10, 25)
        )
        == []
    )
    assert bounds.check_domain_bounds(
        [{"collected_date": "2026-10-26"}], "Livestock", {}, say, date(2026, 10, 25)
    ) == ["Count Date: the date is in the future. Choose today or an earlier date."]
