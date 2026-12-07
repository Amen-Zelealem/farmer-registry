"""Crops, livestock and farm inputs belong to the farmer, not to a land.

Their master register is Farmer, so a row's link_internal_record_id is the
farmer's id. The land a row is on is not recorded for now.
The platform only checks that a table ADD carries *some* link_internal_record_id;
reject anything that is not a known farmer (register row, or intake row while
the form is still a draft), such as a land id sent by an older client.
"""

from openg2p_fastapi_common.context import dbengine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from .domain_validation_utils import is_blank, validation_error


async def validate_farmer_link(records: list[dict], child_label: str) -> None:
    link_ids = {
        str(record.get("link_internal_record_id")).strip()
        for record in records
        if not is_blank(record.get("link_internal_record_id"))
    }
    if not link_ids:
        return

    from ..models.farmer import G2PIntakeFormFarmer, G2PRegisterFarmer

    session_maker = async_sessionmaker(dbengine.get(), expire_on_commit=False)
    async with session_maker() as session:
        found = set(
            (
                await session.scalars(
                    select(G2PRegisterFarmer.internal_record_id).where(
                        G2PRegisterFarmer.internal_record_id.in_(link_ids)
                    )
                )
            ).all()
        )
        missing = link_ids - found
        if missing:
            found_intake = set(
                (
                    await session.scalars(
                        select(G2PIntakeFormFarmer.internal_record_id).where(
                            G2PIntakeFormFarmer.internal_record_id.in_(missing)
                        )
                    )
                ).all()
            )
            missing -= found_intake
    if missing:
        # Said for an officer: the internal ids mean nothing to them.
        validation_error(
            f"{child_label}: a row does not belong to this farmer. Add the row again from the farmer's record."
        )
