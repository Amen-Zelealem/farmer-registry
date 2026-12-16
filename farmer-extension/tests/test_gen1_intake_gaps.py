"""Gen 1 intake gaps: is_farmer, the joiner's relationship to the head, the land's
kebele name and no invented crop end use."""

import asyncio
from unittest.mock import AsyncMock, patch

from openg2p_registry_farmer_extension.odk.transform import intake_sections

from test_odk_mapping import example


def test_an_odk_farmer_is_a_farmer_so_the_farming_type_shows():
    assert intake_sections(example())["farmer_socio_economic_health"][0]["is_farmer"] is True


def test_no_crop_end_use_is_made_up():
    data = example()
    data["crop_information"] = {"crop_repeat": [{"crop_name_rep": "maize"}]}
    assert "end_use" not in intake_sections(data)["farmer_crops_intake"][0]


def test_a_farmer_joining_a_household_keeps_their_relationship_to_the_head():
    data = example()
    data["household_questions"] = {"household_head": "no", "head_registered": "yes",
                                   "relationship_with_head": "Wife"}
    data["matched_household_id"] = "household-1"
    lookup = intake_sections(data)["farmer_household_lookup"][0]
    assert lookup["relationship_to_head"] == "Wife - Head"
    assert lookup["link_internal_record_id"] == "household-1"


def test_a_head_has_no_relationship_to_the_head():
    data = example()
    data["household_questions"] = {"household_head": "yes", "relationship_with_head": "Wife"}
    assert "relationship_to_head" not in intake_sections(data)["farmer_household_lookup"][0]


def test_the_relationship_is_a_farmer_field_checked_against_its_list():
    from openg2p_registry_farmer_extension.register_domain.models import G2PIntakeFormFarmer
    from openg2p_registry_farmer_extension.register_domain.services.coded_values import CHOICES

    assert "relationship_to_head" in G2PIntakeFormFarmer.__table__.columns
    assert CHOICES["relationship_to_head"][0] == "RELATIONSHIP_TO_HEAD"


def test_the_water_sources_asked_once_are_on_each_crop_and_animal():
    data = example()
    data["crop_information"] = {"crop_repeat": [{"crop_name_rep": "maize"}, {"crop_name_rep": "teff"}],
                                "crop_water_source": "rainfall irrigation_ground"}
    data["livestock_info"] = {"livestock_repeat": [{"animal_rep": "cattle", "num_animals": "2"}],
                              "livestock_water_source": "well_water"}
    sections = intake_sections(data)
    assert [crop["water_sources"] for crop in sections["farmer_crops_intake"]] == [["rainfall", "irrigation_ground"]] * 2
    assert sections["farmer_livestock_intake"][0]["water_sources"] == ["well_water"]
    # The farm inputs keep them too, as before.
    assert sections["farmer_farm_inputs_intake"][0]["water_sources"] == ["rainfall", "irrigation_ground"]
    assert sections["farmer_farm_inputs_intake"][0]["livestock_water_sources"] == ["well_water"]


def test_the_gps_accuracy_is_kept_with_the_farmer():
    from openg2p_registry_farmer_extension.register_domain.models import G2PIntakeFormFarmer, G2PRegisterFarmer

    data = example()
    data["farmer_location"] = {"location": "9.03 38.74 2350 4.5"}
    location = intake_sections(data)["farmer_location"][0]
    assert (location["latitude"], location["altitude"], location["accuracy"]) == (9.03, 2350.0, 4.5)
    assert "accuracy" in G2PIntakeFormFarmer.__table__.columns
    assert "accuracy" in G2PRegisterFarmer.__table__.columns


_INDEX = {"140101101001": {"level_mnemonic": "kebele", "level_value_id": "140101101001",
                           "level_value_mnemonic": "Kebele Ten", "parent_level_value_id": None}}


def _land(kebele):
    from openg2p_registry_core.helpers.master_data import MasterDataClient

    from openg2p_registry_farmer_extension.register_domain.services import derivations

    record = {"land_kebele": kebele}
    with patch.object(MasterDataClient, "_load_geo_index", AsyncMock(return_value=_INDEX)):
        asyncio.run(derivations.LandDerivations().derive([record]))
    return record["land_kebele"]


def test_a_land_kebele_code_is_saved_as_its_name():
    assert _land("140101101001") == "Kebele Ten"


def test_a_typed_or_unknown_kebele_is_left_as_sent():
    assert [_land(value) for value in ("Abo", "1", "999999999999", None)] == ["Abo", "1", "999999999999", None]


def test_a_land_area_without_a_unit_is_in_hectares():
    from openg2p_registry_farmer_extension.register_domain.services import derivations

    asked = {"land_size": 2.5}
    derivations._land_record(asked)
    assert (asked["unit"], asked["area_in_hectare"]) == ("HECTARE", 2.5)
    # A unit already given (Gen 1 lands) is kept.
    gen1 = {"land_size": 1, "unit": "ACRE"}
    derivations._land_record(gen1)
    assert gen1["unit"] == "ACRE"
    # A row without an area gets no unit.
    empty = {"land_id": "P-1"}
    derivations._land_record(empty)
    assert "unit" not in empty
