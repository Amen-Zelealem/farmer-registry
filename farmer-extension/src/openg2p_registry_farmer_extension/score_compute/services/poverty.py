import logging
from typing import Any

from openg2p_registry_core.interfaces.g2p_score_compute_interface import (
    G2PScoreComputeInterface,
)

_logger = logging.getLogger(__name__)


class G2PScoreComputeServicePoverty(G2PScoreComputeInterface):
    """
    Poverty score computation for Household records.

    Higher scores indicate higher household vulnerability.
    """

    @staticmethod
    def _to_number(value: Any) -> float:
        if value is None:
            return 0.0

        if hasattr(value, "value"):
            value = value.value

        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    async def compute_score(
        self,
        link_internal_record_id: str,
        contributing_attribute_config: list[dict[str, Any]],
        contributing_attribute_values: dict[str, Any],
    ) -> float:
        """The sum of each configured attribute's value times its weight.

        The rows come from g2p_register_score_contributing_attributes; a row
        that requires computation reads its value from its own lookup table.
        """
        score = 0.0
        for attribute in contributing_attribute_config:
            value = contributing_attribute_values.get(attribute["attribute_name"])
            if attribute.get("attribute_computation_required"):
                value = (attribute.get("attribute_computation_value") or {}).get(str(value))
            score += self._to_number(value) * self._to_number(attribute.get("attribute_weightage"))

        _logger.info("Computed poverty score %.4f for record %s", score, link_internal_record_id)
        return round(score, 4)
