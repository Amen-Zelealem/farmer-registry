"""Filter Farmer notices at the worker's WebSub service boundary."""

import logging
import sys

from openg2p_fastapi_common.context import component_registry
from openg2p_registry_core.helpers import WebsubHelper

from .fr_id_republish import is_publishable_farmer_id


_logger = logging.getLogger(__name__)
FARMER_NOTICE_TOPICS = frozenset({
    "farmer-registry.farmer-profile.changed.v1",
    "farmer-registry.farmer-profile.v1",
    "oan.farmer-reference.changed.v1",
})


class FarmerNoticePublisher(WebsubHelper):
    def publish(self, topic: str, payload: dict | None):
        if topic in FARMER_NOTICE_TOPICS:
            farmer_id = payload.get("farmer_id") if isinstance(payload, dict) else None
            if not is_publishable_farmer_id(farmer_id):
                _logger.info("Skipped Farmer notice without a ten-digit Farmer ID on %s", topic)
                return
            if topic == "farmer-registry.farmer-profile.v1":
                reference = payload.get("farmer_reference")
                if not isinstance(reference, dict) or reference.get("farmer_id") != farmer_id:
                    _logger.info("Skipped Farmer notice with a mismatched profile ID on %s", topic)
                    return
        return super().publish(topic, payload)


def install() -> None:
    if "openg2p_registry_celery_worker.app" not in sys.modules:
        return
    current = WebsubHelper.get_component()
    if current is None or isinstance(current, FarmerNoticePublisher):
        return
    index = component_registry.index(current)
    publisher = FarmerNoticePublisher()
    component_registry.remove(publisher)
    component_registry[index] = publisher
