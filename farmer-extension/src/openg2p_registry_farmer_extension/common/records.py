"""Shared steps the Pula, NRLAIS and NIDP integrations take on the registry's data: pending change
requests, stored files and Master Data checks. Stateless helpers are in helper.py."""
import base64
import io
from typing import Any
from uuid import uuid4

from openg2p_registry_core.models import G2PRegisterChangeRequest
from openg2p_registry_core.models.enum import ApprovalStatusEnum
from sqlalchemy import select
from sqlalchemy.orm import Session

from .helper import invalid_request

# --- Pending change requests --------------------------------------------------------------------


async def refuse_pending(record: str, section_ids: list[str], session, what: str = "NIDP message") -> None:
    """Refuse when any of the record's sections already has a pending change request; `what` begins the message."""
    if not section_ids:
        return
    pending = (await session.execute(
        select(G2PRegisterChangeRequest.section_id).where(
            G2PRegisterChangeRequest.internal_record_id == record,
            G2PRegisterChangeRequest.section_id.in_(section_ids),
            G2PRegisterChangeRequest.approval_status == ApprovalStatusEnum.PENDING.value))).scalars().all()
    if pending:
        raise invalid_request(f"{what}: change request pending for {', '.join(sorted(set(pending)))}; "
                              "send again once it is decided")


# --- Inline partner files ({"__type": "File", ...}) ---------------------------------------------

def store_document(value: dict, session: Session, created_by: str) -> str:
    """Store one inline file as a registry document; returns its document id."""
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


# --- Coded values a partner writes on a form (approval does not check them again) ----------------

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
