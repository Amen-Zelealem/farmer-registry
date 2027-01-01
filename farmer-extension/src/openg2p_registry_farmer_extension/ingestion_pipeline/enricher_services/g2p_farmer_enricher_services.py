import logging
from copy import deepcopy
from typing import Dict

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...common.helper import FARMER_ID_FORMAT, is_farmer_id
from ...common.records import store_document, store_documents
from ...external_integrations.nidp.fayda_data_enrichment import enrich_fayda, fayda_id_holder
from ...external_integrations.nrlais.land_data_enrichment import enrich_land, message_id_of
from ...external_integrations.pula.known_farmer import refuse_known_farmer
from ...external_integrations.pula.sections import CONNECTORS, _ref, prepare_sections
from ...external_integrations.pula.updates import (
    CHILD_SECTIONS, FARMER_REGISTER_ID, SOURCE_ACTORS, match_child_rows, prepare_update)

_logger = logging.getLogger('g2p-payload-enricher-service')


# DCI Payload Enrichers
class G2PDciFarmerCreateEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerCreateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        from ...register_domain.models import G2PRegisterFarmer

        def household_of(household_id, source):
            heads = session.execute(select(G2PRegisterFarmer).where(
                G2PRegisterFarmer.link_internal_record_id == household_id,
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.is_household_head.is_(True))).scalars().all()
            if len(heads) != 1 or str(heads[0].import_source or "").upper() != source:
                raise ValueError("Household head: no single approved registered head from this source "
                                 "has this household")
            return heads[0].link_internal_record_id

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
    """Every farmer update through the Partner API, whatever its source.

    A DCI person record goes on unchanged: the data model's template maps it. A record
    with "sections" changes one section of one registered farmer, named by
    functional_record_id; the pipeline has already classified it as an UPDATE of that
    section and found the farmer. The registry's own part is done here, the same for
    every source (Pula, the dedup service, NRLAIS):

    - a section of the farmer's own register takes one row, which changes the farmer;
    - a section in another register (phones, lands) takes rows matched to the farmer's
      records by CHILD_SECTIONS' field, as oan-pula-integration's direct writer matched
      them: a match is changed (UPDATE, its id), anything else is added (ADD, linked to
      the farmer). The platform's change request worker keeps only the first row, under the
      farmer's id, so Pula's updates do not come here: pula/ingest.py makes their change
      request itself, from these same rules (match_child_rows);
    - lands are checked with NRLAIS, and files are stored.

    Each becomes a change request, approved as the section's AWE policy says.
    """

    def enrich(self, data: Dict, session: Session) -> Dict:
        _logger.info("Processing G2PDciFarmerUpdateEnricherService")
        if not isinstance(data, dict) or "sections" not in data:
            return data
        from openg2p_registry_core.models import G2PRegisterSection

        from ...register_domain.models import G2PRegisterFarmer, G2PRegisterFarmerPhone, G2PRegisterLand

        name, rows, source = prepare_update(deepcopy(data))
        functional_id = data.get("functional_record_id")
        if not _ref(functional_id):
            # A farmer still on a form is updated by the Partner API itself (pula/ingest.py).
            raise ValueError("Update message: functional_record_id names the registered farmer")
        if not is_farmer_id(functional_id):
            raise ValueError(f"Update message: {FARMER_ID_FORMAT}")
        farmers = session.execute(select(G2PRegisterFarmer.internal_record_id).where(
            G2PRegisterFarmer.functional_record_id == functional_id,
            G2PRegisterFarmer.record_status == "ACTIVE")).scalars().all()
        if len(farmers) != 1:
            raise ValueError("Farmer: no single active farmer has this functional_record_id")
        farmer = str(farmers[0])
        if name in CHILD_SECTIONS:
            model = {"farmer_phones": G2PRegisterFarmerPhone, "farmer_lands": G2PRegisterLand}[name]
            key = CHILD_SECTIONS[name]
            current = session.execute(select(model.internal_record_id, getattr(model, key)).where(
                model.link_internal_record_id == farmer,
                model.record_status != "ARCHIVED")).all()
            rows = match_child_rows(name, rows, farmer, {str(value): str(record) for record, value in current
                                                          if value not in (None, "")})
        else:
            section = session.get(G2PRegisterSection, name)
            if section is None or section.section_register_id != FARMER_REGISTER_ID:
                raise ValueError(f"Update {name}: not a section a partner may change")
            if len(rows) != 1:
                raise ValueError(f"Update {name}: one row changes the farmer")
            rows = [{**rows[0], "internal_record_id": farmer, "edit_action": "UPDATE"}]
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
