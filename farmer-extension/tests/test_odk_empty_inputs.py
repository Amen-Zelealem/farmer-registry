"""An ODK intake makes a farm input row only when a farm input, resource or finance question was answered.

Form 2.4.6 never asks agricultural_input, access_to_resource or access_to_finance (relevant false()), so ODK
sends the groups with every leaf null. An empty row would stay on the intake as "Access to finance: required",
with nothing for the person to answer.
"""
from openg2p_registry_farmer_extension.odk.transform import intake_sections


def payload(**groups):
    return {"basic_info": {"personal_info": {"first_name_english": "Test", "father_name_english": "Head",
        "grandfather_name_english": "Person", "gender": "male"}}, "household_questions": {"household_head": "yes"},
        "land_info": {"land_info_repeat": [{"land_id": "PLOT-1", "total_land_area": 1.5}]}, **groups}


def test_unasked_groups_make_no_farm_input_row():
    data = payload(
        agricultural_input={"fertilizer_utilized": None, "pesticide_utilized": None, "insecticide_utilized": None,
                            "improved_seed_utilized": None},
        access_to_resource={"machinery_access": None, "type_of_machinery": None},
        access_to_finance={"finance_access": None, "finance": None})
    assert intake_sections(data)["farmer_farm_inputs_intake"] == []


def test_answered_groups_still_make_one_farm_input_row():
    data = payload(agricultural_input={"fertilizer_utilized": "no", "pesticide_utilized": None},
                   access_to_finance={"finance_access": "no", "finance": None})
    rows = intake_sections(data)["farmer_farm_inputs_intake"]
    assert len(rows) == 1
    assert rows[0]["fertilizer_use"] is False and rows[0]["access_to_finance"] is False
