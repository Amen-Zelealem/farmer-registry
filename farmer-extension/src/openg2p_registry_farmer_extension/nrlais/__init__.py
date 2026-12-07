"""NRLAIS land updates via Partner API data model NRLAIS_LAND_UPDATE."""

from ..odk import NRLAIS_DATA_MODEL  # noqa: E402,F401
NRLAIS_ACTOR = "NRLAIS Land Service"


def install() -> None:
    from .ingest import install as install_ingest
    from .partner_response import install as install_partner_response

    install_ingest()
    install_partner_response()
