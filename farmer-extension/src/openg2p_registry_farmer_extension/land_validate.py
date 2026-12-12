"""Validate one land against NRLAIS on a staff request: the Lands table's Validate button,
served by the staff API as POST /oan/lands/validate.

1. Look it up as a new intake's lands are: NRLAIS directly, then the land service
   (land_lookup.enrich_lands).
2. Save a found or not-found answer as the land service's NRLAIS messages are saved
   (NrlaisIngestService.save_change): on a form still draft or awaiting approval, whose own
   approval covers it; for a land of the register, as a change request in the staff user's name.
   No answer changes nothing.

The change request comes from VALIDATE_SOURCE. The land service's NRLAIS approver, which
61_nrlais_approver.sql asks to decide every land change, approves it only once it has looked
the land up in NRLAIS itself and found the same values: staff choose the land, never the values,
and a request claiming this source with other values waits for an officer.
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

from .land_lookup import LAND_KEYS, LANDS, _enabled, enrich_lands

_logger = logging.getLogger("oan-land-validate")

# The change request's source; the land service's LAND_SVC_VALIDATE_SOURCE_IDS names it.
VALIDATE_SOURCE = "oan-land-validate"

# Outcomes, as the button shows them.
NO_ANSWER = "no_answer"          # NRLAIS and the land service gave no answer; nothing changed
SAVED_ON_FORM = "saved_on_form"  # the form's land holds the new values
SENT = "sent_for_approval"       # a change request for the NRLAIS approver to check and approve


class ValidateError(Exception):
    """A land Validate cannot check; the message says what to do."""


@dataclass
class Result:
    outcome: str
    nrlais_status: str | None = None
    message: str = ""
    change_request_id: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Land:
    internal_record_id: str
    farmer_internal_record_id: str
    land_id: str
    farmer_id: str | None
    geo_hierarchy: object


async def find_land(session, land_record_id: str) -> Land:
    """The land, as the land service lists it: active in the register, or complete on a form
    awaiting approval (land_candidates.sql)."""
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


def look_up(land: Land, env=None) -> dict | None:
    """The land's NRLAIS values, or None when neither NRLAIS nor the land service answered.
    Blocks: run it off the event loop."""
    sections = {
        "farmer_identity": [{"odk_farmer_id": land.farmer_id}],
        "farmer_location": [{"geo_code_hierarchy_json": land.geo_hierarchy}],
        LANDS: [{"internal_record_id": land.internal_record_id, "land_id": land.land_id}],
    }
    # The land service takes the sources it knows; this is a staff request about any land.
    enrich_lands(sections, "ODK", f"validate:{land.internal_record_id}", env=env)
    row = sections[LANDS][0]
    if not row.get("nrlais_status"):
        return None
    fields = {key: row[key] for key in LAND_KEYS if key in row}
    if "land_size" in fields:
        size = float(fields["land_size"])  # the Partner API change takes a number
        fields["land_size"] = int(size) if size.is_integer() else size
    return fields


async def validate(land_record_id: str, *, staff_name: str, bearer_token: str | None,
                   requester_sub: str | None, env=None) -> Result:
    from openg2p_fastapi_common.context import get_async_session_maker
    from openg2p_registry_core.errors import G2PRegistryException

    from .ingestion_pipeline.nrlais_ingest import (
        INTAKE_FORM_PREFIX,
        InvalidNrlaisMessage,
        NrlaisIngestService,
        parse_change,
    )

    env = os.environ if env is None else env
    if not _enabled(env):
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
        return bearer_token

    async with session_maker() as session:
        try:
            saved = await NrlaisIngestService.save_change(
                change, session, source_partner_id=VALIDATE_SOURCE, created_by=staff_name,
                token=staff_token, requester_sub=requester_sub)
        except G2PRegistryException as error:
            raise ValidateError(error.message.removeprefix("NRLAIS message: ")) from None
        await session.commit()
    _logger.info("Validate %s by %s: %s, %s", land_record_id, staff_name, status, saved)
    if saved.startswith(INTAKE_FORM_PREFIX):
        return Result(SAVED_ON_FORM, status, "Saved on the form.")
    return Result(SENT, status, "Sent for approval. The NRLAIS approver checks it against NRLAIS and "
                  "approves it within a few minutes; reload to see the change.", saved)


# --- POST /oan/lands/validate ------------------------------------------------

class LandValidatePayload(BaseModel):
    land_internal_record_id: str = Field(min_length=1, max_length=100)


class LandValidateBody(BaseModel):
    request_payload: LandValidatePayload


class LandValidateRequest(BaseModel):
    request_body: LandValidateBody


def _answer(payload: dict | None = None, error: str | None = None) -> dict:
    """The registry's response envelope: the staff UI's proxy reads errors from its header."""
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
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.prefix = "/oan/lands"
        self.router.tags += ["/oan/lands"]
        self.router.add_api_route("/validate", self.validate_land, methods=["POST"])

    # Validating opens a change request on an approved farmer.
    @require_permissions({"changeRequest:create"})
    async def validate_land(self, request: Request, body: LandValidateRequest):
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
    """Serve POST /oan/lands/validate. Only the staff API does; the extension also runs in the
    Partner API and Celery, which have no staff to ask."""
    import sys

    if "openg2p_registry_staff_api.app" in sys.modules:
        LandValidateController().post_init()
