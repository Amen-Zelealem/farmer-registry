"""Serialize Partner API responses with JSON mode so datetime fields do not 500."""
from fastapi.responses import JSONResponse


def install() -> None:
    try:
        from openg2p_registry_partner_api.ingestion.helpers import request_response_helper as module
    except ImportError:
        return
    helper = module.RequestResponseHelper
    if getattr(helper, "_oan_json_mode", False):
        return
    original = helper._construct_data_model_response

    def _construct_data_model_response(self, response_template_store_id, response):
        if not response_template_store_id:
            return JSONResponse(content=response.model_dump(mode="json"))
        return original(self, response_template_store_id, response)

    helper._construct_data_model_response = _construct_data_model_response
    helper._oan_json_mode = True
