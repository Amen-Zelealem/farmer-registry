"""Native enrichment of a Pula message: documents, land ids and the head's household."""
from copy import deepcopy

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy import select

from ..land_lookup import enrich_lands, message_id_of
from ..odk.enricher import replace_files
from .sections import prepare


class PulaToFarmerIntakeEnricher(G2PPayloadEnricherInterface):
    def enrich(self, data, session):
        from ..register_domain.models import G2PRegisterFarmer

        raw = deepcopy(data.get("payload", data))
        raw.pop("oan_intake_sections", None)

        def household_of(head_pula_id):
            matches = session.execute(select(G2PRegisterFarmer).where(
                G2PRegisterFarmer.pula_id == head_pula_id,
                G2PRegisterFarmer.record_status == "ACTIVE",
                G2PRegisterFarmer.is_household_head.is_(True))).scalars().all()
            if len(matches) != 1 or not matches[0].link_internal_record_id:
                raise ValueError("Household head: no single approved registered head has this Pula farm id")
            return matches[0].link_internal_record_id

        sections = prepare(raw, household_of)
        # NRLAIS land data; never fails the intake (land_lookup.py).
        enrich_lands(sections, "PULA", message_id_of(data))
        actor = str(raw.get("actor") or "system")
        return {"actor": actor, "oan_intake_sections": replace_files(sections, session, actor)}
