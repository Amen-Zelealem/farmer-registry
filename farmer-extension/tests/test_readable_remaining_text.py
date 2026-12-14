"""The plain English the translations give these keys (registry_languages.sql)."""
import definitions

_DOMAIN = definitions.translations()


def test_every_document_slot_has_a_label():
    domain = _DOMAIN
    for kind in ("identity", "bank", "land", "representative", "farmer", "other"):
        for number in range(1, 6):
            label = domain[f"{kind}_document_{number}"]
            name = "Farmer or cooperative" if kind == "farmer" else kind.capitalize()
            assert label == f"{name} document {number}"
            assert "_" not in label


def test_one_fayda_name_for_the_fan_and_the_card():
    domain = _DOMAIN
    # The Fayda ID field takes the FAN only (the FIN is the record's fin) ...
    for key in ("fayda_fin", "foundational_id"):
        assert domain[key] == "Fayda ID (FAN)"
    # ... and the identity document is the Fayda card, which carries both numbers.
    assert domain["FAYDA"] == "Fayda ID (FAN or FIN)"
    for key in ("fayda_fin", "foundational_id", "FAYDA"):
        assert "credential" not in domain[key].lower()


def test_unclear_labels_are_replaced():
    domain = _DOMAIN
    assert domain["disabled"] == "Has a disability"
    assert domain["size_of_group"] == "Household size"
    assert domain["is_primary"] == "Primary phone number"
    assert domain["location_hierarchy"] == "Region, zone, woreda and kebele"
    assert domain["plus_code"] == "Plus code (map location)"
    assert domain["computation_scores"] == domain["household_computation_scores"] == "Poverty score"


def test_task_and_history_words_are_sentence_case():
    domain = _DOMAIN
    for key, text in {"approver": "Approval", "skipped": "Not needed (decided by another approver)", "request_created": "Request created", "stage_completed": "Stage completed"}.items():
        assert domain[key] == text


def test_the_fourth_pass_labels_say_what_the_field_holds():
    block = _DOMAIN
    assert block["other_land_owner"] == "Another land owner in the household"
    assert block["enumerator_accuracy"] == "GPS accuracy when collected (m)"
    assert block["farmer_document"] == "Farmer or cooperative document"
    assert block["total_land_crop_sharing_area"] == "Crop-sharing or other land (ha)"
    assert block["Intake Form"] == "Intake form"


def test_code_texts_match_the_pack():
    block = _DOMAIN
    assert block["BASIC"] == "Basic education"
    assert block["INTERMEDIARY"] == "Intermediate (middle school)"
    assert block["CROP_SHARE"] == "Sharecropper"
    assert block["SELF"] == "Head of household"
