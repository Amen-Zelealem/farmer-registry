"""Inline partner files ({"__type": "File", ...}) stored as registry documents."""
import base64
import io
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session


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
