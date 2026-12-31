"""Helpers the external integrations (Pula, NRLAIS, NIDP) share.

- Partner messages: INTAKE_FORM_PREFIX, the envelope checks (check_size, payload_of, _message), the
  refusal they answer with (_invalid, _refuse_pending).
- The worker's AWE token (service_token), inline partner files (store_document, store_documents),
  coded values on a form (check_coded_values) and the Farmer ID format (is_farmer_id).
"""
import base64
import io
import json
import os
import re
import time
from typing import Any
from uuid import uuid4

import httpx
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models import G2PRegisterChangeRequest
from openg2p_registry_core.models.enum import ApprovalStatusEnum
from sqlalchemy import select
from sqlalchemy.orm import Session

# --- Partner messages ---------------------------------------------------------------------------

# The correlation id of a message saved on a form, in place of a change request's id.
INTAKE_FORM_PREFIX = "intake-form:"
# A whole signed envelope, serialized. A parcel shape is the only large value.
MAX_MESSAGE_BYTES = 1024 * 1024


class InvalidNrlaisMessage(ValueError):
    pass


def check_size(envelope: Any) -> None:
    """Refuse an envelope larger than MAX_MESSAGE_BYTES, before any other work on it."""
    try:
        size = len(json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise InvalidNrlaisMessage("NRLAIS message: the body is not JSON") from None
    if size > MAX_MESSAGE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: the body is larger than {MAX_MESSAGE_BYTES} bytes")


def payload_of(envelope: Any) -> Any:
    """The change: the only record of the DCI message, search_response[0].data.reg_records[0]."""
    try:
        (response,) = envelope["body"]["message"]["search_response"]
        (record,) = response["data"]["reg_records"]
    except (KeyError, TypeError, ValueError):
        raise InvalidNrlaisMessage(
            "NRLAIS message: send one record in message.search_response[0].data.reg_records") from None
    return record


def _message(envelope):
    body = envelope.get("body") if isinstance(envelope, dict) else None
    return body.get("message") if isinstance(body, dict) else None


def _invalid(message: str) -> G2PRegistryException:
    return G2PRegistryException(code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1], message=message)


async def _refuse_pending(record: str, section_ids: list[str], session, what: str = "NIDP message") -> None:
    """A section with a pending change request takes no other; refuse before creating any.
    Also used for Pula updates (pula_ingest.py); `what` begins the message."""
    if not section_ids:
        return
    pending = (await session.execute(
        select(G2PRegisterChangeRequest.section_id).where(
            G2PRegisterChangeRequest.internal_record_id == record,
            G2PRegisterChangeRequest.section_id.in_(section_ids),
            G2PRegisterChangeRequest.approval_status == ApprovalStatusEnum.PENDING.value))).scalars().all()
    if pending:
        raise _invalid(f"{what}: change request pending for {', '.join(sorted(set(pending)))}; "
                       "send again once it is decided")


# --- The worker's AWE token ---------------------------------------------------------------------
# A client-credentials token for intakes the worker finalizes; no user is impersonated.
#
# Without a token the platform finalizes an ingested intake but never starts its
# approval workflow, so it would wait unseen. Configured, as on the deployed
# registry, by REGISTRY_CELERY_WORKERS_AWE_{ENABLED,TOKEN_URL,CLIENT_ID,CLIENT_SECRET}.

PREFIX = "REGISTRY_CELERY_WORKERS_AWE_"
_cache = {}


async def service_token():
    if os.environ.get(PREFIX + "ENABLED", "false").lower() not in ("true", "1", "yes"):
        return None
    url, client_id, secret = (os.environ.get(PREFIX + name, "").strip()
                              for name in ("TOKEN_URL", "CLIENT_ID", "CLIENT_SECRET"))
    if not all((url, client_id, secret)):
        raise RuntimeError("AWE worker client credentials are incomplete: set " + PREFIX
                           + "TOKEN_URL, CLIENT_ID and CLIENT_SECRET, or " + PREFIX + "ENABLED=false")
    key = (url, client_id, secret)
    cached = _cache.get(key)
    if cached and cached[1] > time.monotonic() + 30:
        return cached[0]
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(url, data={"grant_type": "client_credentials",
                                                   "client_id": client_id, "client_secret": secret})
            response.raise_for_status()
            body = response.json()
        token = body["access_token"]
        lifetime = float(body.get("expires_in", 60))
        if not isinstance(token, str) or not token or lifetime <= 0:
            raise ValueError("Invalid token response")
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        # Responses and exceptions can carry credentials; give only a fixed reason.
        raise RuntimeError("AWE worker token acquisition failed: check the worker client and "
                           + PREFIX + "TOKEN_URL") from None
    _cache.clear()
    _cache[key] = (token, time.monotonic() + lifetime)
    return token


# --- Inline partner files -----------------------------------------------------------------------
# Inline partner files ({"__type": "File", ...}) stored as registry documents.

def store_document(value: dict, session: Session, created_by: str) -> str:
    """Store one inline file; its registry document id."""
    from openg2p_registry_core.config import Settings
    from openg2p_registry_core.helpers.document import get_document_handler
    from openg2p_registry_core.helpers.file_validation import validate_file_bytes
    from openg2p_registry_core.helpers.file_validation_profiles import (
        get_upload_validation_profile,
    )
    from openg2p_registry_core.models import G2PRegistryDocument
    from openg2p_registry_core.models.enum import DocumentBucket

    try:
        content = base64.b64decode(value.get("data") or "", validate=True)
    except (ValueError, TypeError):
        raise ValueError("Intake attachment: unreadable file; resend the message with its attachment") from None
    if not content:
        raise ValueError("Intake attachment: empty file; resend the message with its attachment")
    filename = value.get("name") or "attachment"
    content_type = value.get("type") or "application/octet-stream"
    profile = get_upload_validation_profile(DocumentBucket.DOCUMENTS, Settings.get_config(strict=False))
    if profile is not None:
        content_type = validate_file_bytes(content, profile, filename=filename).mime_type
    store_id = get_document_handler().upload(data=io.BytesIO(content), length=len(content),
                                             bucket=DocumentBucket.DOCUMENTS, content_type=content_type)
    document_id = str(uuid4())
    session.add(G2PRegistryDocument(document_id=document_id, document_store_id=store_id,
                                    bucket=DocumentBucket.DOCUMENTS, source_filename=filename,
                                    created_by=created_by))
    return document_id


def store_documents(value: Any, session: Session, created_by: str) -> Any:
    """`value` with every inline file in it replaced by its stored document id."""
    if isinstance(value, dict):
        if value.get("__type") == "File":
            return store_document(value, session, created_by)
        return {key: store_documents(item, session, created_by) for key, item in value.items()}
    if isinstance(value, list):
        return [store_documents(item, session, created_by) for item in value]
    return value


# --- Coded values on a form ---------------------------------------------------------------------
# Coded values a partner writes on a draft or pending form, checked against Master Data.
#
# The form's Submit checked its coded values (coded_values.py) and approval does not check them
# again, so a value a partner writes on a form already submitted (pula_ingest.py, nrlais/ingest.py)
# is checked here, as the form's own save would have. Only the values sent are checked.

class InvalidFormValue(ValueError):
    """A coded value not on its Master Data list."""


class MasterDataUnavailable(RuntimeError):
    """Master Data could not be read: a temporary failure, for the sender to retry."""


async def check_coded_values(register: str, records: list[dict], what: str) -> None:
    """Refuse `records`' values that are not on their Master Data lists; `what` begins the message."""
    from ..register_domain.services.coded_values import CHOICES_BY_REGISTER

    if register not in CHOICES_BY_REGISTER or not records:
        return
    from ..register_domain.services import _load
    from ..register_domain.services.coded_values import stored_value_check
    from ..register_domain.services.widget_rules import _Say

    _, _, messages = await _load()
    problems, unread = await stored_value_check(records, _Say(messages), register)
    if problems:
        raise InvalidFormValue(f"{what}: " + "; ".join(dict.fromkeys(problems)))
    if unread:
        raise MasterDataUnavailable(f"{what}: Master Data could not be read to check its coded values; "
                                    "send it again later")


# --- Farmer ID ----------------------------------------------------------------------------------

FARMER_ID_FORMAT = "Farmer ID must be FR- followed by exactly 10 digits"


def is_farmer_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"FR-[0-9]{10}", value) is not None
