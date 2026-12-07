"""Crop, livestock and farm-input rows belong to the farmer: the intake checks
the row's farmer in its own submission scope."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from openg2p_registry_core.errors import G2PRegistryException

from openg2p_registry_farmer_extension.register_domain.services import intake_context


def test_normal_domain_validation_keeps_its_original_parent_link():
    records = [{"link_internal_record_id": "registered-farmer"}]
    assert asyncio.run(intake_context.validation_records(records, "Crop")) is records


def test_own_uncommitted_farmer_is_checked_in_the_intake_session_without_mutating_payload():
    records = [{"link_internal_record_id": "new-farmer", "commodity": "CROP_MAIZE", "season": "SEASON_MEHER"}]
    session = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(submission_id="submission-1")))
    token = intake_context.current_intake.set((session, "submission-1"))
    try:
        normalized = asyncio.run(intake_context.validation_records(records, "Crop"))
        assert normalized == [{"commodity": "CROP_MAIZE", "season": "SEASON_MEHER"}]
        assert records[0]["link_internal_record_id"] == "new-farmer"
        assert session.get.call_args.args[1] == ("submission-1", "new-farmer")
    finally:
        intake_context.current_intake.reset(token)


def test_another_intakes_farmer_cannot_satisfy_current_intake_validation():
    session = SimpleNamespace(get=AsyncMock(side_effect=[SimpleNamespace(submission_id="another-intake"), None]))
    token = intake_context.current_intake.set((session, "submission-1"))
    try:
        with pytest.raises(G2PRegistryException, match="Crop records: a row does not belong to the farmer on this form"):
            asyncio.run(intake_context.validation_records([{"link_internal_record_id": "foreign-farmer"}], "Crop"))
    finally:
        intake_context.current_intake.reset(token)
