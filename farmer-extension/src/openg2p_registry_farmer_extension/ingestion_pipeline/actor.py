"""An ingested intake's creator: the ODK collector, or the Pula or ATI Imported Records integration, not "system".

Celery's task_prerun records the ingest id, which the intake service reads at creation.
"""
import contextvars
import logging

from . import ODK_DATA_MODEL, IMPORTED_RECORDS_ACTOR, IMPORTED_RECORDS_DATA_MODEL, PULA_ACTOR, PULA_DATA_MODEL

_logger = logging.getLogger(__name__)
INGEST_TASK = "ingest_data_worker"
PLATFORM_ACTOR = "system"
# Connectors whose intakes are created by the integration itself, whatever the payload says.
CONNECTOR_ACTORS = {PULA_DATA_MODEL: PULA_ACTOR, IMPORTED_RECORDS_DATA_MODEL: IMPORTED_RECORDS_ACTOR}

_ingest_id = contextvars.ContextVar("oan_ingest_id", default=None)


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def collector(classified, enriched) -> str:
    """The creator of an ODK, Pula or ATI Imported Records ingest; "system" for any other."""
    if classified is None or enriched is None or \
            classified.data_model_id not in (ODK_DATA_MODEL, *CONNECTOR_ACTORS):
        return PLATFORM_ACTOR
    if classified.data_model_id in CONNECTOR_ACTORS:
        return CONNECTOR_ACTORS[classified.data_model_id]
    data = enriched.enriched_data_json
    if not isinstance(data, dict):
        return PLATFORM_ACTOR
    # The enricher returns the submission itself; accept the connector's
    # payload envelope too, as the transform does.
    if isinstance(data.get("payload"), dict):
        data = data["payload"]
    survey = data.get("survey_metadata") if isinstance(data.get("survey_metadata"), dict) else {}
    system = data.get("__system") if isinstance(data.get("__system"), dict) else {}
    # The named collector first: Central's account may be a shared device.
    return _text(survey.get("enumerator_name")) or _text(system.get("submitterName")) or PLATFORM_ACTOR


def ingest_active() -> bool:
    """True while the worker is processing an ingest (it saves and finalizes
    without a person)."""
    return _ingest_id.get() is not None


async def ingest_actor(session, created_by):
    """The creator to record for a submission the worker is creating now."""
    ingest_id = _ingest_id.get()
    if created_by != PLATFORM_ACTOR or not ingest_id:
        return created_by
    from openg2p_registry_core.models import (
        IncomingClassifiedData,
        IncomingEnrichedTransformedData,
    )

    classified = await session.get(IncomingClassifiedData, ingest_id)
    enriched = await session.get(IncomingEnrichedTransformedData, ingest_id)
    return collector(classified, enriched)


def _record_ingest(sender=None, args=None, kwargs=None, **_):
    if getattr(sender, "name", None) != INGEST_TASK:
        return
    from ..register_domain.services.required_fields import refusals

    ingest_id = (kwargs or {}).get("ingest_id") or (args[0] if args else None)
    _ingest_id.set(ingest_id if isinstance(ingest_id, str) else None)
    refusals.set({})


def _forget_ingest(sender=None, **_):
    if getattr(sender, "name", None) == INGEST_TASK:
        from ..register_domain.services.required_fields import refusals

        _ingest_id.set(None)
        refusals.set(None)


def install() -> None:
    """Listen for the ingest task, in the Celery worker only."""
    try:
        from celery.signals import task_postrun, task_prerun
    except ImportError:  # the staff and partner APIs have no Celery
        return
    task_prerun.connect(_record_ingest, weak=False)
    task_postrun.connect(_forget_ingest, weak=False)
