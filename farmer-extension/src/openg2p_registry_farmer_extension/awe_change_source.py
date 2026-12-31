"""Where a change request comes from, in its AWE context: change_source.

AWE decides a stage's skip_if on the request's context alone, which holds the section and the
change's own fields, not who made the change. 61_partner_auto_approve.sql skips every stage of
an NRLAIS land change and of an NIDP profile change, so AWE approves it at once
(all_stages_skipped), keeps it in its history, and calls the registry back, which approves the
change request as it does an officer's decision.

change_source is set only by the registry's own code, around its own create_change_request
call (marked), never from the change request's fields: a Staff API caller chooses created_by
and source_partner_id (sender_app_mnemonic), so those cannot say where a change came from.
- NRLAIS: NrlaisIngestService._create_change_request, for NRLAIS's signed message
  (nrlais/ingest.py) and the Lands table's Validate (nrlais/validate.py), whose values the
  registry looked up in NRLAIS itself;
- NIDP: nidp.ingest.update_fayda_information, for the dedup service's signed Fayda result.

The change request's own change_request_source is the other thing a caller cannot choose: the
Staff API never sets it (STAFF_PORTAL), and the platform's partner worker makes its PARTNER
change requests as "system". The registry's own change requests (NRLAIS's messages, Validate,
the dedup service, Pula's updates) pass REGISTRY_SOURCE, so made_by_registry tells them apart at
approval: only they keep a land's NRLAIS result and a farmer's Fayda status
(derivations.keep_registry_results).
"""
import contextvars
from contextlib import contextmanager

CONTEXT_FIELD = "change_source"
_source: contextvars.ContextVar[str | None] = contextvars.ContextVar("oan_change_source", default=None)
REGISTRY_SOURCE = "PARTNER"  # ChangeRequestSourceEnum.PARTNER
PARTNER_WORKER_ACTOR = "system"  # created_by of the platform partner worker's change requests


def made_by_registry(change_request) -> bool:
    """True for a change request the registry's own code made (REGISTRY_SOURCE, not "system")."""
    source = getattr(change_request, "change_request_source", None)
    return (str(getattr(source, "value", source)) == REGISTRY_SOURCE
            and getattr(change_request, "created_by", None) != PARTNER_WORKER_ACTOR)


@contextmanager
def marked(source: str):
    """Change requests created inside this block carry change_source `source`."""
    token = _source.set(source)
    try:
        yield
    finally:
        _source.reset(token)


def install() -> None:
    """Add change_source to the context of a marked change request's approval request."""
    from openg2p_registry_core.services.g2p_awe_integration_service import G2PAweIntegrationService

    original = G2PAweIntegrationService.start_change_request_workflow
    if getattr(original, "_oan_change_source", False):
        return

    async def start_change_request_workflow(self, session, change_request, change_payload, **kwargs):
        source = _source.get()
        if source:
            # Only the context is built from this list (policy context_field_names).
            change_payload = [*(change_payload or []), {CONTEXT_FIELD: source}]
        return await original(self, session, change_request, change_payload, **kwargs)

    start_change_request_workflow._oan_change_source = True
    G2PAweIntegrationService.start_change_request_workflow = start_change_request_workflow
