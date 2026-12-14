"""Return why an ingested form was held, so staff can see it.

The reason is stored in the submission's remarks (required_fields.route_to_review)
but the platform's submission response has no such field. install() adds it to
the response models, before the API's routes are built from them;
household_intake's service fills it.
"""

from typing import Optional

from pydantic.fields import FieldInfo


def reason_to_return(submission) -> str | None:
    """The remarks of a form still held as a draft; nothing once submitted."""
    if str(getattr(submission, "draft_status", "") or "").upper() != "DRAFT":
        return None
    return submission.remarks


def install() -> None:
    from openg2p_registry_core.schemas import intake_form, register_payload, register_response

    modules = (intake_form, register_payload, register_response)
    for module in (intake_form, register_payload):
        model = module.SubmissionResponsePayload
        if "remarks" not in model.model_fields:
            model.model_fields["remarks"] = FieldInfo(annotation=Optional[str], default=None)
            model.model_rebuild(force=True)
    # The response envelopes hold the payload's schema; rebuild them too.
    for module in modules:
        for value in list(vars(module).values()):
            if isinstance(value, type) and hasattr(value, "model_fields") and "response_payload" in value.model_fields:
                value.model_rebuild(force=True)
