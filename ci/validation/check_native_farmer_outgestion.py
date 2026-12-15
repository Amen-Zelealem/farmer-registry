"""Exercise Farmer outgestion with the native workers and their owned CI database."""

import asyncio
import json
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4


async def check_farmer_outgestion(engine, root):
    import httpx
    from sqlalchemy import select

    from openg2p_registry_celery_worker.tasks.outgest_data_publish_worker import outgest_data_publish_worker
    from openg2p_registry_celery_worker.tasks.outgest_data_transformation_worker import outgest_data_transformation_worker
    from openg2p_registry_core.helpers import TemplateHelper
    from openg2p_registry_core.models import (
        G2PRegisterDefinition,
        OutgoingRawData,
        OutgoingTransformedDataPayload,
        ProcessStatusEnum,
    )
    from openg2p_registry_extensions.fr_id_republish import FARMER_REGISTER_ID, _republish, json_safe_fanout
    from openg2p_registry_extensions.register_domain.models import G2PRegisterFarmer

    farmer_key = str(uuid4())
    placeholder, allocated = "TEMP-" + uuid4().hex, "FR-0000000001"
    now = datetime.now(UTC).replace(tzinfo=None)
    maker = engine.get_async_session_maker()
    async with maker() as session:
        definition = await session.get(G2PRegisterDefinition, FARMER_REGISTER_ID)
        farmer = G2PRegisterFarmer(internal_record_id=farmer_key, functional_record_id=placeholder,
                                  first_name="Synthetic", created_by="ci", created_at=now,
                                  last_approved_by="ci", last_approved_at=now)
        session.add(farmer)
        await session.flush()
        await json_safe_fanout()(definition, farmer, session, change_request_id="ci-first-snapshot:" + farmer_key,
                                 approved_by="ci", approved_at=now, changed_by="ci", changed_at=now)
        await session.commit()

    async def output_ids():
        async with maker() as session:
            return set((await session.scalars(select(OutgoingRawData.outgest_id).where(
                OutgoingRawData.internal_record_id == farmer_key))).all())

    async def process(outgest_id, functional_id):
        await asyncio.to_thread(outgest_data_transformation_worker.run, outgest_id)
        await asyncio.to_thread(outgest_data_publish_worker.run, outgest_id)
        async with maker() as session:
            row = await session.get(OutgoingRawData, outgest_id)
            output = await session.get(OutgoingTransformedDataPayload, outgest_id)
            assert output.transformed_data_json["farmer_id"] == functional_id
            assert row.transformation_status == row.publish_status == ProcessStatusEnum.PROCESSED.value
            assert row.transformation_number_of_attempts == row.publish_number_of_attempts == 1
            assert row.transformation_latest_error_code is None
            assert row.publish_latest_error_code is None

    template = (root / "farmer-extension/src/openg2p_registry_farmer_extension/templates"
                / "farmer_registry_farmer_profile_changed_v1.j2").read_text(encoding="utf-8")
    response = httpx.Response(200, request=httpx.Request("POST", "http://websub.invalid/hub/"))
    # Substitute the template object store and the final HTTP call. The workers
    # still resolve the seeded metadata, render, update PostgreSQL and run the publisher.
    with patch.object(TemplateHelper.get_component(), "get_template", return_value=template), \
            patch.object(httpx.Client, "post", return_value=response) as websub:
        first, = await output_ids()
        await process(first, placeholder)
        websub.assert_not_called()

        async with maker() as session:
            farmer = await session.get(G2PRegisterFarmer, farmer_key)
            farmer.functional_record_id = allocated
            await session.commit()

        assert await _republish(maker) == 1
        again, = (await output_ids()) - {first}
        await process(again, allocated)
        assert await _republish(maker) == 0
        assert await output_ids() == {first, again}
        websub.assert_called_once()
        data = websub.call_args.kwargs["data"]
        assert data["hub.topic"] == "farmer-registry.farmer-profile.changed.v1"
        assert json.loads(data["hub.content"])["farmer_id"] == allocated
    print(json.dumps({"native_farmer_outgestion": "PASS", "placeholder_websub_calls": 0,
                      "allocated_websub_calls": 1, "retries": 0}), flush=True)
