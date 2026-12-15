"""Staff cannot set where a record came from through the intake save.

import_source and odk_instance_id are written by ingestion. No section shows
them, so change requests already refuse them; the intake save must not take them.
"""

import asyncio
from types import SimpleNamespace

import pytest
from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService
from openg2p_registry_farmer_extension.register_domain.services.household_intake import (
    HouseholdCheckedIntakeFormDataService,
)


@pytest.fixture
def saved(monkeypatch):
    """The arguments the platform's save received."""
    received = {}

    async def platform_save(self, *args, **kwargs):
        received.update(kwargs)

    monkeypatch.setattr(G2PIntakeFormDataService, "save_intake_form_submission", platform_save)
    return received


def save(payload):
    service = object.__new__(HouseholdCheckedIntakeFormDataService)
    asyncio.run(service.save_intake_form_submission(
        submission_id=None, section_id="s", section_payload=payload, section_register_id="r",
        form_id="f", register_id="r", created_by="officer"))


def test_staff_save_drops_the_record_source(saved):
    payload = [{"first_name": "Abebe", "import_source": "ODK", "odk_instance_id": "uuid:1#farmer-1"},
               {"first_name": "Almaz", "import_source": "PULA"}]

    save(payload)

    assert saved["section_payload"] == [{"first_name": "Abebe"}, {"first_name": "Almaz"}]
    assert saved["created_by"] == "officer"


def test_a_stored_source_survives_a_staff_save(saved):
    """A held ODK draft the officer corrects keeps the source ingestion gave it."""
    save([{"first_name": "Abebe", "import_source": None, "odk_instance_id": ""}])

    core = object.__new__(G2PIntakeFormDataService)
    row = SimpleNamespace(first_name="Abeb", import_source="ODK", odk_instance_id="uuid:1")
    from openg2p_registry_farmer_extension.register_domain import models

    model = models._FarmerIntakeForm
    record = dict(saved["section_payload"][0])
    asyncio.run(core._update_existing_record(row, core._build_record_data(record, record, model), model))

    assert (row.first_name, row.import_source, row.odk_instance_id) == ("Abebe", "ODK", "uuid:1")
