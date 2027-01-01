import logging
from copy import deepcopy
from typing import Dict

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy.orm import Session

from ...common.records import store_document, store_documents
from ...external_integrations.nidp.fayda_data_enrichment import enrich_fayda, fayda_id_holder
from ...external_integrations.nrlais.land_data_enrichment import enrich_land, message_id_of
from ...external_integrations.pula.known_farmer import refuse_known_farmer, registered_household
from ...external_integrations.pula.sections import CONNECTORS, prepare_sections
from ...external_integrations.pula.updates import SOURCE_ACTORS, prepare_registered_update

_logger = logging.getLogger('g2p-payload-enricher-service')


# DCI Payload Enrichers
class G2PDciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    """A new farmer's sections (Pula, Imported Records) for the intake form: checked (pula/sections.py), refused when
    the farmer is known, looked up in NRLAIS and NIDP, and its files stored. Any other message passes unchanged."""

    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerCreateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        household_of = registered_household(session)
        sections, source = prepare_sections(deepcopy(data), household_of)
        connector = CONNECTORS[source]
        # Before any lookup or upload.
        if connector.farmer_id:
            refuse_known_farmer(session, connector, sections["farmer_identity"][0][connector.farmer_id])
        enrich_land(sections, source, message_id_of(data))
        enrich_fayda(sections, store=lambda photo: store_document(photo, session, connector.actor),
                     held_by=fayda_id_holder(session))
        return {"actor": connector.actor,
                "oan_intake_sections": store_documents(sections, session, connector.actor)}


class G2PDciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    """An update to one section of a registered farmer, from any source, as change request rows
    (pula/updates.py); lands are looked up in NRLAIS and files stored.

    No seeded data model names this enricher: Pula's updates are made change requests by pula/ingest.py."""

    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerUpdateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        name, rows, source = prepare_registered_update(deepcopy(data), session)
        sections = {name: rows}
        if name == "farmer_lands":
            enrich_land(sections, source, message_id_of(data))
        actor = SOURCE_ACTORS[source]
        return {"actor": actor, "oan_intake_sections": store_documents(sections, session, actor)}


class G2PDciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerDeleteEnricherService")
        return data

# SPDCI Payload Enrichers
class G2PSpdciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerCreateEnricherService")
        return data

class G2PSpdciFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerUpdateEnricherService")
        return data

class G2PSpdciFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PSpdciFarmerDeleteEnricherService")
        return data

# UNDP Payload Enrichers
class G2PUndpFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerCreateEnricherService")
        return data

class G2PUndpFarmerUpdateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerUpdateEnricherService")
        return data

class G2PUndpFarmerDeleteEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PUndpFarmerDeleteEnricherService")
        return data
