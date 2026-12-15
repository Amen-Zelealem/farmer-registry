"""One household for the farmers of one ODK submission.

Each additional farmer on a submission is ingested as a farmer of their own
(odk/members.py), but the household exists only once the main farmer is
approved. So they are joined at approval, in whichever order they are approved.
"""

from sqlalchemy import select, update

_ADDITIONAL = "#farmer-"


def split_instance(instance_id) -> tuple[str | None, bool]:
    """(the submission's instance id, whether this is an additional farmer)."""
    if not instance_id:
        return None, False
    main, separator, _ = str(instance_id).partition(_ADDITIONAL)
    return main, bool(separator)


async def share_submission_household(row, session) -> None:
    """Link the approved `row` and its submission's other farmers to one household.

    A farmer who already has a household keeps it."""
    from ..models import G2PRegisterFarmer

    main, additional = split_instance(getattr(row, "odk_instance_id", None))
    # Only the ODK ingest names an instance id this way.
    if main is None or getattr(row, "import_source", None) != "ODK":
        return
    if additional:
        if not row.link_internal_record_id:
            household = await session.scalar(select(G2PRegisterFarmer.link_internal_record_id).where(
                G2PRegisterFarmer.odk_instance_id == main,
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.import_source == "ODK",
                G2PRegisterFarmer.link_internal_record_id.is_not(None)).limit(1))
            if household:
                row.link_internal_record_id = household
                await session.flush()
    elif row.link_internal_record_id:
        await session.execute(update(G2PRegisterFarmer).where(
            # The instance id comes from the sender: % and _ in it are literal.
            G2PRegisterFarmer.odk_instance_id.startswith(main + _ADDITIONAL, autoescape=True),
            G2PRegisterFarmer.record_status == "ACTIVE",
            G2PRegisterFarmer.import_source == "ODK",
            G2PRegisterFarmer.link_internal_record_id.is_(None),
        ).values(link_internal_record_id=row.link_internal_record_id))
