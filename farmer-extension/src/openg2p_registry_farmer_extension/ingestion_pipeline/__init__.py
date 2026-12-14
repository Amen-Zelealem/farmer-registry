"""Partner messages (ODK, Pula, ATI Imported Records, NRLAIS, NIDP) on their way into the registry."""

# Data model row ids.
ODK_DATA_MODEL = "odk_to_farmer_intake"
PULA_DATA_MODEL = "pula_to_farmer_intake"
IMPORTED_RECORDS_DATA_MODEL = "imported_records_to_farmer_intake"
NRLAIS_DATA_MODEL = "nrlais_land_update"
NIDP_DATA_MODEL = "nidp_fayda_update"
SIGNED_DATA_MODELS = frozenset({ODK_DATA_MODEL, PULA_DATA_MODEL, IMPORTED_RECORDS_DATA_MODEL, NRLAIS_DATA_MODEL,
                                NIDP_DATA_MODEL})

PULA_ACTOR = "Pula Integration"
IMPORTED_RECORDS_ACTOR = "ATI Imported Records"


def install() -> None:
    from .actor import install as install_actor
    from .signed_ingest import install as install_signed_ingest

    install_signed_ingest()
    install_actor()
