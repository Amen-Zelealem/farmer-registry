import sys
from unittest.mock import Mock

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_farmer_extension import farmer_notice_publish as notices


@pytest.mark.parametrize("topic", sorted(notices.FARMER_NOTICE_TOPICS))
def test_notice_publisher_forwards_only_canonical_farmer_ids(monkeypatch, topic):
    send = Mock()
    monkeypatch.setattr(notices.WebsubHelper, "publish", send)
    publisher = object.__new__(notices.FarmerNoticePublisher)

    for farmer_id in ("FR-000000000001", "TEMP-abc", "FR-１２３４５６７８９０"):
        publisher.publish(topic, {"farmer_id": farmer_id, "farmer_reference": {"farmer_id": farmer_id}})
    publisher.publish(topic, None)
    send.assert_not_called()

    valid = {"farmer_id": "FR-0000000001", "farmer_reference": {"farmer_id": "FR-0000000001"}}
    publisher.publish(topic, valid)
    send.assert_called_once_with(topic, valid)


def test_profile_rejects_a_malformed_nested_farmer_id(monkeypatch):
    send = Mock()
    monkeypatch.setattr(notices.WebsubHelper, "publish", send)
    publisher = object.__new__(notices.FarmerNoticePublisher)
    publisher.publish("farmer-registry.farmer-profile.v1", {
        "farmer_id": "FR-0000000001",
        "farmer_reference": {"farmer_id": "FR-000000000001"},
    })
    send.assert_not_called()


def test_worker_uses_farmer_notice_publisher_and_passes_through_other_topics(monkeypatch):
    from openg2p_fastapi_common.context import component_registry

    send = Mock()
    monkeypatch.setattr(notices.WebsubHelper, "publish", send)
    monkeypatch.setitem(sys.modules, "openg2p_registry_celery_worker.app", Mock())
    previous = list(component_registry)
    try:
        component_registry[:] = []
        notices.WebsubHelper()
        notices.install()
        publisher = notices.WebsubHelper.get_component()
        assert isinstance(publisher, notices.FarmerNoticePublisher)
        notices.install()
        assert list(component_registry) == [publisher]
        payload = {"unrelated": True}
        publisher.publish("another-topic", payload)
        send.assert_called_once_with("another-topic", payload)
    finally:
        component_registry[:] = previous
