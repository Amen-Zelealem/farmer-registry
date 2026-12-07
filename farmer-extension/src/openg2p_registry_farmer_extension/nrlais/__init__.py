"""NRLAIS land data from oan-land-api-integration, through the Partner API.

The service checks registered lands against NRLAIS and posts what it found to
the Partner API as a signed envelope (data model NRLAIS_LAND_UPDATE, row id
nrlais_land_update, meta_data/site-configuration/63_nrlais_ingestion.sql):

  POST /partner/ingest_data?data_model=NRLAIS_LAND_UPDATE
  {"header":  {"message_id": ..., "sender_id": "nrlais-land-partner", "signature": ...,
               "signature_algorithm": "RS256"},
   "message": {"payload": {"farmer_internal_record_id": ..., "section_id": "farmer_lands",
                           "rows": [{"internal_record_id": <land>, "land_size": ..., ...}]}}}

The platform's ingest only adds new records, so this data model is handled here
(ingest.py): each message becomes one change request on the existing farmer,
which goes to AWE like any other. nrlais-approver decides it there
(awe_meta_data/61_nrlais_approver.sql), so the land keeps its history,
audit and approval trail, and an officer can still reject. Only lands change:
the farmer's own record (latitude, longitude) never does. The answer's
correlation id is the change request id; a repeated message id gets it back.
"""

# The data model row id. The service names the model by its mnemonic, NRLAIS_LAND_UPDATE.
from ..odk import NRLAIS_DATA_MODEL  # noqa: E402,F401  (kept in one place)
# Shown as the change request's author.
NRLAIS_ACTOR = "NRLAIS Land Service"


def install() -> None:
    from .ingest import install as install_ingest
    from .partner_response import install as install_partner_response

    install_ingest()
    install_partner_response()
