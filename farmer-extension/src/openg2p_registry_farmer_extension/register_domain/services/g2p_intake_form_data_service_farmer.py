"""Farmer-registry override of the platform intake data service.

Registered by the extension Initializer BEFORE the core initializer so that
G2PIntakeFormDataService.get_component() (an isinstance lookup over the component
registry, first match wins) resolves to this subclass. Finalize is changed:
Household submissions get the cross-section roster check the per-section hooks
cannot provide. ISO text in DateTime columns is parsed (intake_datetimes.py). And a land keeps
its stored NRLAIS result, unless its land id changes: then it was another parcel's.
"""
import logging

from openg2p_registry_core.services.intake_form_data_service import G2PIntakeFormDataService
from sqlalchemy import inspect

from .household_submission_validation import (
    HOUSEHOLD_REGISTER_MNEMONIC,
    validate_household_submission,
)
from .intake_datetimes import datetime_value, parse_datetime_strings

_logger = logging.getLogger("g2p-register-domain-service")

# What NRLAIS said of a parcel (external_integrations/nrlais/ingest.py): an empty status is looked up again.
NRLAIS_RESULT = ("nrlais_status", "nrlais_checked_at", "shape_type", "shape_coordinates_json")


def without_stale_nrlais(existing, record_data: dict) -> dict:
    """record_data, keeping the NRLAIS result as stored. Only NRLAIS writes it: a staff form shows it
    read only, and a form opened before a Validate or a land service update holds an older one.
    Cleared instead when the land gets another land id, as the result was another parcel's."""
    if not getattr(existing, "nrlais_status", None):
        return record_data
    if "land_id" in record_data:
        before, after = (str(value or "").strip() for value in (existing.land_id, record_data["land_id"]))
        if before != after:
            return {**record_data, **dict.fromkeys(NRLAIS_RESULT)}
    if not any(key in record_data for key in NRLAIS_RESULT):
        return record_data
    return {key: value for key, value in record_data.items() if key not in NRLAIS_RESULT}

class G2PFarmerIntakeFormDataService(G2PIntakeFormDataService):
    async def finalize_submission_with_session(self, submission_id: str, session, *args, **kwargs):
        submission = await self._get_submission_or_error(submission_id, session)
        register_definition = await self._get_register_definition(submission.register_id, session)
        if getattr(register_definition, "register_mnemonic", None) == HOUSEHOLD_REGISTER_MNEMONIC:
            await validate_household_submission(submission.submission_id, session)
        return await super().finalize_submission_with_session(submission_id, session, *args, **kwargs)

    async def _update_existing_record(self, existing, record_data: dict, model_class, session=None) -> None:
        if getattr(model_class, "__tablename__", None) == "g2p_intake_form_lands":
            record_data = without_stale_nrlais(existing, record_data)
        await super()._update_existing_record(existing, record_data, model_class, session)

    def _convert_date_strings_to_objects(self, data_dict: dict, model_class) -> dict:
        converted = super()._convert_date_strings_to_objects(data_dict, model_class)
        return parse_datetime_strings(converted, inspect(model_class).columns)

    def _normalize_model_value(self, value, key: str, mapper):
        value = super()._normalize_model_value(value, key, mapper)
        return datetime_value(value, mapper.columns[key] if key in mapper.columns else None)
