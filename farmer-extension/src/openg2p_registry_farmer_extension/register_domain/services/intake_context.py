"""Keep parent validation inside the native intake transaction.

The upstream domain validator opens another session and cannot see the farmer just
saved by the worker. Native intake parent validation remains authoritative;
this scope also checks explicit links before delegating all other domain rules.
Change requests and normal domain validation retain the upstream path.
"""
from contextvars import ContextVar

from openg2p_registry_farmer_extension.register_domain.services.domain_validation_utils import validation_error

current_intake = ContextVar("oan_current_intake", default=None)


# The child registers whose rows belong to the farmer, as the form titles them.
ROW_NAMES = {"Crop": "Crop records", "Livestock": "Livestock records", "FarmInputs": "Farm input records"}


async def validation_records(records, mnemonic):
    scope = current_intake.get()
    if scope is None or mnemonic not in ("Crop", "Livestock", "FarmInputs"):
        return records
    from ..models import G2PIntakeFormFarmer, G2PRegisterFarmer

    session, submission_id = scope
    normalized = []
    for record in records:
        candidate = dict(record)
        link = candidate.pop("link_internal_record_id", None)
        if link:
            # The parent is the farmer (master register Farmer): the farmer on
            # this form, or an approved registered farmer. The land is not
            # recorded for now.
            intake_farmer = await session.get(G2PIntakeFormFarmer, (submission_id, str(link)))
            registered_farmer = None if intake_farmer else await session.get(G2PRegisterFarmer, str(link))
            if not ((intake_farmer and intake_farmer.submission_id == submission_id) or registered_farmer):
                validation_error(f"{ROW_NAMES[mnemonic]}: a row does not belong to the farmer on this form. "
                                 "Add the row again in this form.")
        normalized.append(candidate)
    return normalized
