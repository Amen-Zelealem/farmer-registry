"""Whether the registry already has a new farmer's source id (docs/pula-intake.md, section 3)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .sections import Connector


def refuse_known_farmer(session: Session, connector: Connector, farmer_id: str) -> None:
    """Refuse a new farmer whose source id the registry already has; one id at a time."""
    session.execute(select(func.pg_advisory_xact_lock(
        func.hashtext("farmer-source-id:" + connector.farmer_id), func.hashtext(farmer_id))))
    found = known_farmer(session, connector, farmer_id)
    if found:
        raise ValueError(f"Intake identity: {connector.farmer_id} {farmer_id} is already {found}; "
                         "send a change to that farmer as an update")


def known_farmer(session: Session, connector: Connector, farmer_id: str) -> str | None:
    """Where the registry has this farmer: register, open intake or pending message; else None."""
    from openg2p_registry_core.models import (
        G2PIntakeFormSubmission,
        IncomingClassifiedData,
        IncomingEnrichedTransformedData,
    )
    from openg2p_registry_core.models.enum import ApprovalStatusEnum, ProcessStatusEnum, RecordStatusEnum

    from ...register_domain.models import G2PIntakeFormFarmer, G2PRegisterFarmer

    farmer = session.execute(
        select(G2PRegisterFarmer.functional_record_id, G2PRegisterFarmer.internal_record_id)
        .where(getattr(G2PRegisterFarmer, connector.farmer_id) == farmer_id,
               G2PRegisterFarmer.record_status != RecordStatusEnum.ARCHIVED.value)
        .limit(1)).first()
    if farmer:
        return f"registered as farmer {farmer[0] or farmer[1]}"
    intake = session.execute(
        select(G2PIntakeFormSubmission.application_reference)
        .join(G2PIntakeFormFarmer, G2PIntakeFormFarmer.submission_id == G2PIntakeFormSubmission.submission_id)
        .where(getattr(G2PIntakeFormFarmer, connector.farmer_id) == farmer_id,
               G2PIntakeFormSubmission.approval_status.not_in(
                   (ApprovalStatusEnum.REJECTED.value, ApprovalStatusEnum.CANCELLED.value)),
               G2PIntakeFormSubmission.register_ingest_process_status != ProcessStatusEnum.PROCESSED.value)
        .limit(1)).first()
    if intake:
        return f"on intake {intake[0]}"
    sent_id = IncomingEnrichedTransformedData.enriched_data_json[
        ("oan_intake_sections", "farmer_identity", 0, connector.farmer_id)].as_string()
    waiting = session.execute(
        select(IncomingClassifiedData.ingest_id)
        .join(IncomingEnrichedTransformedData,
              IncomingEnrichedTransformedData.ingest_id == IncomingClassifiedData.ingest_id)
        .where(IncomingClassifiedData.data_model_id == connector.data_model,
               IncomingClassifiedData.ingestion_status.in_(
                   (ProcessStatusEnum.PENDING.value, ProcessStatusEnum.PROCESSING.value)),
               sent_id == farmer_id)
        .limit(1)).first()
    if waiting:
        return f"in message {waiting[0]}, on its way to an intake"
    return None
