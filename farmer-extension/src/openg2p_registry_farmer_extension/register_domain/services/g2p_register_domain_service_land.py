import logging

from openg2p_registry_core.services import G2PRegisterDomainService

from .domain_validation_utils import fallback_record_name

_logger = logging.getLogger("g2p-register-domain-service")


class G2PRegisterDomainServiceLand(G2PRegisterDomainService):
    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        _logger.info("Constructing search text for land")

        keys = [
            "land_ownership_type",
            "land_size",
            "unit",
            "current_land_use",
            "farming_type",
            "means_of_acquisition",
            "latitude",
            "longitude",
            "altitude",
            "plus_code",
            "address_line_1",
            "address_line_2",
            "postal_code",
            "country_code",
            "shape_type",
        ]
        search_text = []
        if extra:
            search_text.extend(
                str(value).strip() for value in extra if str(value).strip()
            )
        search_text.extend(
            str(payload.get(key) or "").strip()
            for key in keys
            if str(payload.get(key) or "").strip()
        )

        return " ".join(search_text).strip()

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        _logger.info("Constructing record name for land")

        keys = ["land_size", "unit", "current_land_use"]
        record_name = []
        if extra:
            record_name.extend(str(item).strip() for item in extra if str(item).strip())
        record_name.extend(
            str(payload.get(key) or "").strip()
            for key in keys
            if str(payload.get(key) or "").strip()
        )

        return " ".join(record_name).strip() or fallback_record_name(payload, "Land")
