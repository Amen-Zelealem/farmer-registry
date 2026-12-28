"""Gen 1 parity: family counts per farmer, empty member entries, location names
from Master Data, one household for a submission's farmers and the reason a
draft was held."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openg2p_registry_farmer_extension.odk.transform import intake_sections

from test_odk_mapping import example


def test_every_farmer_keeps_their_own_family_counts():
    data = example()
    data["socio_economic_data"] |= {"size_of_family": "6", "number_of_males_in_family": "3",
                                    "number_of_females_in_family": "3", "number_of_children_in_family": "2"}
    socio = intake_sections(data)["farmer_socio_economic_health"][0]
    assert (socio["family_size"], socio["family_male_members"], socio["family_female_members"],
            socio["family_children"]) == (6, 3, 3, 2)


def test_an_empty_member_entry_is_not_a_member():
    data = example()
    data["household_questions"] = {}
    data["other_hh_members"] = {"other_hh_members_repeat": [{"name": None, "member_gender": None}]}
    assert intake_sections(data)["hh_members"] == []


_UNITS = (("COUNTRY", "ET", "Ethiopia"), ("REGION", "ET14", "Addis Ababa"), ("ZONE", "ET1401", "Gulele Subcity"),
          ("WOREDA", "140101", "Wereda 01"), ("KEBELE", "140101101001", "1"))
_INDEX = {unit: {"level_mnemonic": level, "level_value_id": unit, "level_value_mnemonic": name,
                 "parent_level_value_id": _UNITS[position - 1][1] if position else None}
          for position, (level, unit, name) in enumerate(_UNITS)}


def _derive(record):
    """Through the platform's own Master Data client; only its read is replaced."""
    from openg2p_registry_core.helpers.master_data import MasterDataClient

    from openg2p_registry_farmer_extension.register_domain.services import derivations

    with patch.object(MasterDataClient, "_load_geo_index", AsyncMock(return_value=_INDEX)):
        asyncio.run(derivations.FarmerDerivations().derive([record]))
    return record


def test_location_names_and_parents_come_from_master_data():
    record = _derive({"geo_lowest_level_value_id": "140101101001", "geo_code_hierarchy_json": json.dumps(
        {"hierarchy": [{"level_mnemonic": "WOREDA", "level_value_id": "999999",
                        "level_value_mnemonic": "999999"}]})})
    assert (record["region_name"], record["zone_name"], record["woreda_name"], record["kebele_name"]) == (
        "Addis Ababa", "Gulele Subcity", "Wereda 01", "1")
    assert [u["level_value_id"] for u in record["geo_code_hierarchy_json"]["hierarchy"]] == [
        "ET", "ET14", "ET1401", "140101", "140101101001"]


def test_an_unknown_location_is_left_as_sent():
    sent = {"hierarchy": [{"level_mnemonic": "REGION", "level_value_id": "X", "level_value_mnemonic": "X"}]}
    record = _derive({"geo_lowest_level_value_id": "X", "geo_code_hierarchy_json": sent})
    assert record["geo_code_hierarchy_json"] == sent and record["region_name"] == "X"


def test_a_text_location_is_replaced_by_the_master_data_object():
    record = _derive({"geo_lowest_level_value_id": "140101101001", "geo_code_hierarchy_json": json.dumps(
        {"hierarchy": [{"level_mnemonic": "WOREDA", "level_value_id": "999999",
                        "level_value_mnemonic": "999999"}]})})
    assert isinstance(record["geo_code_hierarchy_json"], dict)
    assert [u["level_value_id"] for u in record["geo_code_hierarchy_json"]["hierarchy"]] == [
        "ET", "ET14", "ET1401", "140101", "140101101001"]


def test_an_odk_location_stays_an_object_through_the_real_farmer_models():
    from openg2p_registry_core.services import G2PGeoHierarchyService
    from openg2p_registry_farmer_extension.odk.transform import location
    from openg2p_registry_farmer_extension.register_domain.models import G2PIntakeFormFarmer, G2PRegisterFarmer

    hierarchy = {"hierarchy": [{"level_mnemonic": "KEBELE", "level_value_id": "140101101001",
                                 "level_value_mnemonic": "1"}]}
    service = SimpleNamespace(get_geo_hierarchy_sync=lambda unit_id: hierarchy)
    with patch.object(G2PGeoHierarchyService, "get_component", return_value=service):
        row = location({"region": "ET14", "zone": "ET1401", "woreda": "140101", "kebele": "140101101001"}, None)
        intake = G2PIntakeFormFarmer(**row)
        register = G2PRegisterFarmer(**{key: getattr(intake, key) for key in row})
    assert isinstance(intake.geo_code_hierarchy_json, dict)
    assert isinstance(register.geo_code_hierarchy_json, dict)
    assert register.geo_code_hierarchy_json == row["geo_code_hierarchy_json"]


def test_the_main_farmer_is_found_from_an_additional_farmer():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import split_instance

    assert split_instance("uuid:abc#farmer-2") == ("uuid:abc", True)
    assert split_instance("uuid:abc") == ("uuid:abc", False)
    assert split_instance(None) == (None, False)


def test_an_additional_farmer_joins_the_main_farmers_household():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import (
        share_submission_household,
    )

    row = SimpleNamespace(odk_instance_id="uuid:abc#farmer-1", link_internal_record_id=None,
                          internal_record_id="extra", import_source="ODK")
    session = SimpleNamespace(scalar=AsyncMock(return_value="household-1"), execute=AsyncMock(),
                              flush=AsyncMock())
    asyncio.run(share_submission_household(row, session))
    assert row.link_internal_record_id == "household-1"
    session.execute.assert_not_called()


def test_the_main_farmer_brings_in_additional_farmers_approved_earlier():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import (
        share_submission_household,
    )

    row = SimpleNamespace(odk_instance_id="uuid:abc", link_internal_record_id="household-1",
                          internal_record_id="main", import_source="ODK")
    session = SimpleNamespace(scalar=AsyncMock(), execute=AsyncMock(), flush=AsyncMock())
    asyncio.run(share_submission_household(row, session))
    statement = str(session.execute.await_args.args[0].compile(compile_kwargs={"literal_binds": True}))
    assert "household-1" in statement and "uuid:abc#farmer-" in statement.replace("/", "")


def test_a_farmer_from_elsewhere_is_left_alone():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import (
        share_submission_household,
    )

    row = SimpleNamespace(odk_instance_id=None, link_internal_record_id=None, internal_record_id="web")
    session = SimpleNamespace(scalar=AsyncMock(), execute=AsyncMock(), flush=AsyncMock())
    asyncio.run(share_submission_household(row, session))
    session.scalar.assert_not_called()
    session.execute.assert_not_called()


def test_a_submission_response_carries_the_reason_it_was_held():
    from openg2p_registry_core.schemas import intake_form, register_payload

    from openg2p_registry_farmer_extension.register_domain.services.review_reason import install

    install()
    for module in (intake_form, register_payload):
        assert "remarks" in module.SubmissionResponsePayload.model_fields
    built = register_payload.SubmissionResponsePayload.model_construct(remarks="Phone number: 12")
    assert built.remarks == "Phone number: 12"


def test_the_reason_reaches_the_response_envelope():
    from openg2p_registry_core.schemas import register_payload, register_response

    from openg2p_registry_farmer_extension.register_domain.services.review_reason import install

    install()
    envelope = [value for value in vars(register_response).values() if isinstance(value, type)
                and getattr(value, "model_fields", {}).get("response_payload") is not None
                and "Optional[openg2p_registry_core.schemas.register_payload.SubmissionResponsePayload]"
                in str(value.model_fields["response_payload"].annotation).replace("typing.", "")]
    payload = register_payload.SubmissionResponsePayload.model_construct(remarks="Phone number: 12")
    for model in envelope:
        dumped = model.model_construct(response_payload=payload).model_dump(warnings=False)
        assert dumped["response_payload"]["remarks"] == "Phone number: 12"
    assert "remarks" in register_payload.SubmissionResponsePayload.model_json_schema()["properties"]


def test_an_instance_id_is_matched_literally_and_only_among_odk_farmers():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import (
        share_submission_household,
    )

    row = SimpleNamespace(odk_instance_id="%", link_internal_record_id="household-1",
                          internal_record_id="main", import_source="ODK")
    session = SimpleNamespace(scalar=AsyncMock(), execute=AsyncMock(), flush=AsyncMock())
    asyncio.run(share_submission_household(row, session))
    statement = session.execute.await_args.args[0].compile()
    assert "ESCAPE" in str(statement) and "/%#farmer-" in statement.params.values()
    assert "ODK" in statement.params.values() and "ACTIVE" in statement.params.values()


def test_a_farmer_who_did_not_come_from_odk_is_not_linked():
    from openg2p_registry_farmer_extension.register_domain.services.submission_household import (
        share_submission_household,
    )

    row = SimpleNamespace(odk_instance_id="uuid:abc#farmer-1", link_internal_record_id=None,
                          internal_record_id="web", import_source="WEB")
    session = SimpleNamespace(scalar=AsyncMock(), execute=AsyncMock(), flush=AsyncMock())
    asyncio.run(share_submission_household(row, session))
    session.scalar.assert_not_called()


def test_a_sent_submission_may_not_claim_to_be_an_additional_farmer():
    from openg2p_registry_farmer_extension.odk.members import claims_to_be_additional

    assert claims_to_be_additional({"meta": {"instanceID": "uuid:abc#farmer-1"}})
    assert claims_to_be_additional({"__id": "uuid:abc#farmer-1"})
    # A message without the "payload" wrapper is read as the payload, as the enricher reads it.
    assert claims_to_be_additional({"payload": {"__id": "uuid:abc#farmer-1"}})
    assert claims_to_be_additional({"payload": {"payload": {"meta": {"instanceID": "uuid:abc#farmer-1"}}}})
    assert not claims_to_be_additional({"meta": {"instanceID": "uuid:abc"}})


def test_the_reason_is_returned_only_while_the_form_is_a_draft():
    from openg2p_registry_farmer_extension.register_domain.services.review_reason import reason_to_return

    assert reason_to_return(SimpleNamespace(draft_status="DRAFT", remarks="why")) == "why"
    assert reason_to_return(SimpleNamespace(draft_status="FINAL", remarks="why")) is None


def test_the_reason_is_in_the_response_the_api_serves():
    from openg2p_registry_core.schemas import intake_form

    from openg2p_registry_farmer_extension.register_domain.services.review_reason import install

    install()
    payload = intake_form.SubmissionResponsePayload.model_construct(remarks="Phone number: 12")
    body = intake_form.SubmissionResponseBody.model_construct(response_payload=payload)
    served = intake_form.SubmissionResponse.model_construct(response_body=body).model_dump(warnings=False)
    assert served["response_body"]["response_payload"]["remarks"] == "Phone number: 12"
    schema = intake_form.SubmissionResponse.model_json_schema()
    assert "remarks" in schema["$defs"]["SubmissionResponsePayload"]["properties"]
