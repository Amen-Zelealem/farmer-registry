"""The Lands table's Validate button (POST /oan/lands/validate): look one land up in NRLAIS and save the answer.

Staff choose the land, never the values; the save is update_land_information's, so AWE approves it at once.
"""
import asyncio
import logging
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from fastapi import Request
from iam_core.user_auth.decorators import require_permissions
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.helpers.auth_token import bearer_from_request, requester_sub_from_request
from pydantic import BaseModel, Field
from sqlalchemy import text

from .land_data_enrichment import is_enabled
from .lookup import Land, look_up  # noqa: F401 - Land is part of this module's API

_logger = logging.getLogger("oan-land-validate")

# The change request's source, as the land service's LAND_SVC_VALIDATE_SOURCE_IDS names it.
VALIDATE_SOURCE = "oan-land-validate"

# Outcomes, as the button shows them.
NO_ANSWER = "no_answer"          # NRLAIS and the land service gave no answer; nothing changed
SAVED_ON_FORM = "saved_on_form"  # the form's land holds the new values
SENT = "sent_for_approval"       # a change request, which AWE approves at once


class ValidateError(Exception):
    """A land Validate cannot check; the message says what to do."""


@dataclass
class Result:
    """What Validate did, as the button shows it."""

    outcome: str
    nrlais_status: str | None = None
    message: str = ""
    change_request_id: str | None = None

    def as_dict(self) -> dict:
        """The result as the response payload."""
        return asdict(self)


async def find_land(session, land_record_id: str) -> Land:
    """The land from oan_land_enrichment_candidates (nrlais/candidates.sql); ValidateError when not listed."""
    row = (await session.execute(text(
        "SELECT land_internal_record_id, farmer_internal_record_id, land_id, farmer_id, "
        "farmer_geo_code_hierarchy_json FROM oan_land_enrichment_candidates "
        "WHERE land_internal_record_id = :id LIMIT 1"), {"id": land_record_id})).first()
    if row is None:
        raise ValidateError("Only a saved land with a Land ID can be validated. On a form, give it a size "
                            "and unit too and save it first.")
    if not row[1]:
        raise ValidateError("This land has no farmer to change.")
    return Land(str(row[0]), str(row[1]), str(row[2]), row[3], row[4])


async def validate(land_record_id: str, *, staff_name: str, bearer_token: str | None,
                   requester_sub: str | None, env=None) -> Result:
    """Look the land up and save a found or not-found answer; no answer changes nothing."""
    from openg2p_fastapi_common.context import get_async_session_maker
    from openg2p_registry_core.errors import G2PRegistryException

    from ...common.helper import (
        INTAKE_FORM_PREFIX,
        InvalidNrlaisMessage,
    )
    from .ingest import (
        NrlaisIngestService,
        parse_change,
    )

    env = os.environ if env is None else env
    if not is_enabled(env):
        raise ValidateError("NRLAIS validation is turned off on this registry (OAN_LAND_LOOKUP_ENABLED).")
    session_maker = get_async_session_maker()
    async with session_maker() as session:
        land = await find_land(session, land_record_id)

    fields = await asyncio.to_thread(look_up, land, env)
    if fields is None:
        return Result(NO_ANSWER, message="NRLAIS did not answer. Nothing was changed; try again later.")
    status = fields.get("nrlais_status")
    try:
        change = parse_change({"farmer_internal_record_id": land.farmer_internal_record_id,
                               "section_id": "farmer_lands",
                               "rows": [{"internal_record_id": land.internal_record_id, **fields}]})
    except InvalidNrlaisMessage as error:
        _logger.warning("Validate %s: NRLAIS values refused: %s", land_record_id, error)
        raise ValidateError("NRLAIS answered with values this registry cannot store.") from None

    async def staff_token():
        """The staff user's own token, so the change request is made in their name."""
        return bearer_token

    async with session_maker() as session:
        try:
            saved = await NrlaisIngestService.update_land_information(
                change, session, source_partner_id=VALIDATE_SOURCE, created_by=staff_name,
                token=staff_token, requester_sub=requester_sub)
        except G2PRegistryException as error:
            raise ValidateError(error.message.removeprefix("NRLAIS message: ")) from None
        await session.commit()
    _logger.info("Validate %s by %s: %s, %s", land_record_id, staff_name, status, saved)
    if saved.startswith(INTAKE_FORM_PREFIX):
        return Result(SAVED_ON_FORM, status, "Saved on the form.")
    return Result(SENT, status, "Sent for approval. It is approved automatically within a minute",
                  saved)


# --- POST /oan/lands/validate ------------------------------------------------

class LandValidatePayload(BaseModel):
    """The land to validate."""

    land_internal_record_id: str = Field(min_length=1, max_length=100)


class LandValidateBody(BaseModel):
    """The request body."""

    request_payload: LandValidatePayload


class LandValidateRequest(BaseModel):
    """The registry's request envelope."""

    request_body: LandValidateBody


def _answer(payload: dict | None = None, error: str | None = None) -> dict:
    """The registry's response envelope; the staff UI's proxy reads errors from its header."""
    return {
        "response_header": {
            "response_status": "ERROR" if error else "SUCCESS",
            "response_error_code": "G2P-REQ-400" if error else "",
            "response_error_message": error or "",
            "response_timestamp": datetime.now(timezone.utc).isoformat(),
        },
        "response_body": {"response_payload": payload},
    }


class LandValidateController(BaseController):
    """The staff API's /oan/lands routes."""

    def __init__(self, **kwargs):
        """Add POST /oan/lands/validate."""
        super().__init__(**kwargs)
        self.router.prefix = "/oan/lands"
        self.router.tags += ["/oan/lands"]
        self.router.add_api_route("/validate", self.validate_land, methods=["POST"])

    @require_permissions({"changeRequest:create"})  # it can open a change request on an approved farmer
    async def validate_land(self, request: Request, body: LandValidateRequest):
        """Validate the requested land; errors come back in the response header."""
        land = body.request_body.request_payload.land_internal_record_id
        try:
            result = await validate(land, staff_name=getattr(request.state.auth, "name", None) or "Unknown",
                                    bearer_token=bearer_from_request(request),
                                    requester_sub=requester_sub_from_request(request))
        except ValidateError as error:
            return _answer(error=str(error))
        except Exception:
            _logger.exception("Validate %s failed", land)
            return _answer(error="The land could not be validated. Try again later.")
        return _answer(result.as_dict())


def install() -> None:
    """Serve POST /oan/lands/validate, in the staff API only."""
    import sys

    if "openg2p_registry_staff_api.app" in sys.modules:
        LandValidateController().post_init()
