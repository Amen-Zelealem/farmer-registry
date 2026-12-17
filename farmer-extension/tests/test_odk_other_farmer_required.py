"""What an ODK other farmer's intake is asked for, as the section metadata says it (the staff UI and the server
evaluate the same rules): a FIN stands in for the Fayda ID (FAN), and the map pin is asked of a farmer entered on
the web only."""
import importlib
import json
import re
import sys
import types
from pathlib import Path

_SRC = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
_package = types.ModuleType("oan_services_pure")
_package.__path__ = [str(_SRC / "register_domain/services")]
sys.modules.setdefault("oan_services_pure", _package)
fi = importlib.import_module("oan_services_pure.form_integrity")

FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
SECTIONS = (_SRC / "meta_data/register-metadata/g2p_register_sections.sql").read_text(encoding="utf-8")


def widget(section, widget_id):
    block = re.search(rf"\('{FARMER}','{section}'.*?,'(\{{.*?\}})',(?:TRUE|FALSE),", SECTIONS, re.S).group(1)
    return next(w for w in fi._widgets(json.loads(block)) if w["widget-id"] == widget_id)


def state(section, widget_id, record):
    return fi.widget_state(widget(section, widget_id), {FARMER: record})


def test_a_fin_stands_in_for_the_fayda_id():
    with_id = {"has_national_id": True}
    assert state("farmer_identity", "foundational_id", with_id) == (True, True)
    assert state("farmer_identity", "foundational_id", {**with_id, "fin": "123456789012"}) == (True, False)
    assert state("farmer_identity", "foundational_id", {"has_national_id": False})[0] is False


def test_the_map_pin_is_asked_of_a_farmer_entered_on_the_web_only():
    assert state("farmer_gps_location", "farmer_latitude", {}) == (True, True)
    assert state("farmer_gps_location", "farmer_latitude", {"import_source": "ODK"}) == (True, False)


def test_the_commodities_are_not_required_because_no_one_condition_separates_the_farming_types():
    # An ODK other farmer answers a farming type (crop or mixed) but is never sent crops, so no rule on
    # the farming type can hold web crop and mixed farmers to the commodities and spare them. The form
    # enforces it at the source for the head and hides it for other farmers.
    from openg2p_registry_farmer_extension.register_domain.codelists import RENAMED

    crop, mixed, livestock = (RENAMED["FARMING_TYPE"][key] for key in ("CROP", "MIXED", "LIVESTOCK"))
    pieces = {crop[i:j] for i in range(len(crop)) for j in range(i + 1, len(crop) + 1)}
    assert not [p for p in pieces if p in crop and p in mixed and p not in livestock]
    assert state("farmer_socio_economic_health", "commodities_past_two_years", {"farming_type": crop})[1] is False
