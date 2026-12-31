"""Farmer-registry override of the platform intake data service.

Registered by the extension Initializer BEFORE the core initializer so that
G2PIntakeFormDataService.get_component() (an isinstance lookup over the component
registry, first match wins) resolves to this subclass. Finalize is changed:
Household submissions get the cross-section roster check the per-section hooks
cannot provide. ISO text in DateTime columns is parsed (intake_datetimes.py). A land's NRLAIS
result is NRLAIS's alone (nrlais/lookup.py): a staff or file-import save never sets it, a land keeps
the one stored, and loses it when its land id changes: then it was another parcel's. Likewise a
farmer's Fayda status is NIDP's alone (nidp/fayda_data_enrichment.py): a staff or file-import save never sets it,
so a changed Fayda ID always resets it (67_fayda_id_changed.sql) and nidp/recheck.py asks again.
"""
import logging

from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService
from sqlalchemy import inspect

from ...external_integrations.nrlais.lookup import cleared_nrlais_result, land_id_changed, without_nrlais_result
from ...external_integrations.nidp.fayda_data_enrichment import without_fayda_status
from .household_submission_validation import (
    HOUSEHOLD_REGISTER_MNEMONIC,
    validate_household_submission,
)
from .intake_datetimes import datetime_value, parse_datetime_strings

_logger = logging.getLogger("g2p-register-domain-service")

LAND_TABLE = "g2p_intake_form_lands"


def without_stale_nrlais(existing, record_data: dict) -> dict:
    """record_data, keeping the NRLAIS result as stored. Only NRLAIS writes it: a staff form shows it
    read only, and a form opened before a Validate or a land service update holds an older one.
    Cleared instead when the land gets another land id, as the result was another parcel's."""
    if not getattr(existing, "nrlais_status", None):
        return record_data
    if "land_id" in record_data and land_id_changed(existing.land_id, record_data["land_id"]):
        return cleared_nrlais_result(record_data)
    return without_nrlais_result(record_data)


def from_person(record_data: dict, land: bool) -> dict:
    """A row saved by staff or a file import: without a Fayda status, and a land without an NRLAIS
    result. The worker saving an intake it built from an enriched message keeps what the checks
    gave (nidp/fayda_data_enrichment.py, nrlais/lookup.py)."""
    from ...ingestion_pipeline.actor import ingest_active

    if ingest_active():
        return record_data
    record_data = without_fayda_status(record_data)
    return without_nrlais_result(record_data) if land else record_data

class G2PFarmerIntakeFormDataService(G2PIntakeFormDataService):
    async def finalize_submission_with_session(self, submission_id: str, session, *args, **kwargs):
        submission = await self._get_submission_or_error(submission_id, session)
        register_definition = await self._get_register_definition(submission.register_id, session)
        if getattr(register_definition, "register_mnemonic", None) == HOUSEHOLD_REGISTER_MNEMONIC:
            await validate_household_submission(submission.submission_id, session)
        return await super().finalize_submission_with_session(submission_id, session, *args, **kwargs)

    def _build_intake_row_data(self, payload_record: dict, intake_class, *args, **kwargs) -> dict:
        record_data = super()._build_intake_row_data(payload_record, intake_class, *args, **kwargs)
        return from_person(record_data, getattr(intake_class, "__tablename__", None) == LAND_TABLE)

    async def _update_existing_record(self, existing, record_data: dict, model_class, session=None) -> None:
        if getattr(model_class, "__tablename__", None) == LAND_TABLE:
            record_data = without_stale_nrlais(existing, record_data)
        await super()._update_existing_record(existing, record_data, model_class, session)

    def _convert_date_strings_to_objects(self, data_dict: dict, model_class) -> dict:
        converted = super()._convert_date_strings_to_objects(data_dict, model_class)
        return parse_datetime_strings(converted, inspect(model_class).columns)

    def _normalize_model_value(self, value, key: str, mapper):
        value = super()._normalize_model_value(value, key, mapper)
        return datetime_value(value, mapper.columns[key] if key in mapper.columns else None)
