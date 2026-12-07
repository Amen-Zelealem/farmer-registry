"""The Partner API's plain (untemplated) answers, serialised in JSON mode.

The platform renders an ingest answer without a response template as
JSONResponse(response.model_dump()), which fails on the answer's datetime
(response_timestamp): every error, and any data model without a template,
then comes back as HTTP 500 "Unknown Error". An error is always rendered without
a template, because the controller learns the template only from a successful
ingest. NRLAIS_LAND_UPDATE has no template and its sender needs the error code
and message (a pending change request is retried, a refused message is not), so
the answer is dumped in JSON mode here. Templated answers are unchanged.
"""
from fastapi.responses import JSONResponse


def install() -> None:
    try:
        from openg2p_registry_partner_api.ingestion.helpers import request_response_helper as module
    except ImportError:  # not the Partner API process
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
