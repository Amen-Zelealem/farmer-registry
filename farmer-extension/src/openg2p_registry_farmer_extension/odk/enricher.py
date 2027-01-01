"""Supported synchronous ODK enricher: documents, stable land links and household lookup."""
import base64
import io
import logging
from copy import deepcopy
from uuid import uuid4

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import select

from ..external_integrations.nidp.fayda_data_enrichment import enrich_fayda, fayda_id_holder
from ..external_integrations.nrlais.land_data_enrichment import enrich_land, message_id_of
from .transform import intake_sections

_logger = logging.getLogger(__name__)


def store_file(value, session, created_by):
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
        raise ValueError("ODK attachment: unreadable file; resend the submission with its attachment") from None
    if not content:
        raise ValueError("ODK attachment: empty file; resend the submission with its attachment")
    filename = value.get("name") or "attachment"
    content_type = value.get("type") or "application/octet-stream"
    profile = get_upload_validation_profile(DocumentBucket.DOCUMENTS, Settings.get_config(strict=False))
    if profile is not None:
        content_type = validate_file_bytes(content, profile, filename=filename).mime_type
    store_id = get_document_handler().upload(data=io.BytesIO(content), length=len(content),
        bucket=DocumentBucket.DOCUMENTS, content_type=content_type)
    document_id = str(uuid4())
    session.add(G2PRegistryDocument(document_id=document_id, document_store_id=store_id,
        bucket=DocumentBucket.DOCUMENTS, source_filename=filename, created_by=created_by))
    # The native enrichment transaction owns commit/rollback; no global cache,
    # independent DB transaction or reference to another ingest's documents.
    return document_id


def replace_files(value, session, actor):
    if isinstance(value, dict):
        if value.get("__type") == "File":
            return store_file(value, session, actor)
        return {key: replace_files(item, session, actor) for key, item in value.items()}
    if isinstance(value, list):
        return [replace_files(item, session, actor) for item in value]
    return value


def instance_id(raw) -> str | None:
    """The ODK submission's instance id, as the transform stores it (odk_instance_id)."""
    value = (raw.get("meta") or {}).get("instanceID") or raw.get("__id")
    if not value:
        return None
    return str(value).strip() or None


def already_received(session, instance) -> str | None:
    """The application reference of an intake that already holds this ODK
    submission. Collect and Central can send the same submission again (a
    retry, a re-push); the ingest is deduplicated by its message id only, so
    the copy would otherwise become a second draft of the same farmer."""
    from openg2p_registry_core.models import G2PIntakeFormSubmission

    from ..register_domain.models import G2PIntakeFormFarmer

    if not instance:
        return None
    reference = session.execute(
        select(G2PIntakeFormSubmission.application_reference)
        .join(G2PIntakeFormFarmer, G2PIntakeFormFarmer.submission_id == G2PIntakeFormSubmission.submission_id)
        .where(G2PIntakeFormFarmer.odk_instance_id == instance)
        .limit(1)).scalar()
    return reference if isinstance(reference, str) and reference else None


def registered_member(session, reference) -> dict | None:
    """The one approved farmer with this ODK Farmer ID, as a household member
    row. As in Gen1, a submission naming an unknown ID is still registered."""
    from ..register_domain.models import G2PRegisterFarmer

    matches = session.execute(select(G2PRegisterFarmer).where(
        G2PRegisterFarmer.odk_farmer_id == str(reference or ""),
        G2PRegisterFarmer.record_status == "ACTIVE")).scalars().all() if reference else []
    if len(matches) != 1:
        _logger.warning("ODK member Farmer ID %s: no single approved farmer has it", reference)
        return None
    farmer = matches[0]
    return {"first_name": farmer.first_name, "middle_name": farmer.middle_name, "last_name": farmer.last_name,
            "gender": farmer.gender, "birth_date": str(farmer.birth_date) if farmer.birth_date else None,
            "odk_member_id": str(reference)}


class OdkToFarmerIntakeEnricher(G2PPayloadEnricherInterface):
    def enrich(self, data, session):
        from ..register_domain.models import G2PRegisterFarmer

        raw = deepcopy(data.get("payload", data))
        received = already_received(session, instance_id(raw))
        if received:
            raise ValueError(f"ODK submission already received as {received}; this copy is not registered again")
        raw.pop("matched_household_id", None)
        raw.pop("oan_intake_sections", None)
        raw.pop("registered_member", None)
        actor = (raw.get("survey_metadata") or {}).get("enumerator_name") or \
            (raw.get("__system") or {}).get("submitterName") or "system"
        raw = replace_files(raw, session, str(actor))
        lands = (raw.get("land_info") or {}).get("land_info_repeat") or raw.get("land_info_repeat") or []
        for land in lands:
            land["oan_land_id"] = str(uuid4())
        questions = raw.get("household_questions") or {}
        if str(questions.get("household_head", "")).lower() in ("no", "false", "0") and \
                str(questions.get("head_registered", "")).lower() in ("yes", "true", "1"):
            reference = questions.get("member_reference_id") or raw.get("member_reference_id")
            matches = session.execute(select(G2PRegisterFarmer).where(
                G2PRegisterFarmer.odk_farmer_id == str(reference or ""),
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.is_household_head.is_(True))).scalars().all()
            if len(matches) != 1 or not matches[0].link_internal_record_id:
                raise ValueError("Household head: enter the ODK Farmer ID of one approved registered head with a household")
            raw["matched_household_id"] = matches[0].link_internal_record_id
        elif str(questions.get("member_registered", "")).lower() in ("yes", "true", "1"):
            raw["registered_member"] = registered_member(session, questions.get("member_reference_id"))
        raw["oan_intake_sections"] = intake_sections(raw)
        enrich_land(raw["oan_intake_sections"], "ODK", message_id_of(data))
        enrich_fayda(raw["oan_intake_sections"], store=lambda photo: store_file(photo, session, str(actor)),
                     held_by=fayda_id_holder(session))
        return raw
