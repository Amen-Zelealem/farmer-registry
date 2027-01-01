"""Partner updates to a registered farmer always start AWE, which approves them (awe_change_source.py)."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
PIPELINE = EXT / "ingestion_pipeline"
NRLAIS = EXT / "external_integrations/nrlais"
NIDP = EXT / "external_integrations/nidp"
PULA = EXT / "external_integrations/pula"


@pytest.mark.parametrize("path", [NRLAIS / "ingest.py", NIDP / "ingest.py"])
def test_each_partner_change_request_starts_awe(path):
    source = path.read_text(encoding="utf-8")
    assert "bearer_token=await token()" in source or "bearer_token=await service_token()" in source
    assert "_approve_change_request_core" not in source and "update_mode" not in source


def test_update_mode_is_gone():
    assert not (PIPELINE / "update_mode.py").exists()


def test_staff_land_validation_keeps_its_approval():
    land_validate = NRLAIS / "validate.py"
    assert "direct" not in land_validate.read_text(encoding="utf-8").split("update_land_information(", 1)[1].split(")", 1)[0]


def test_pula_form_updates_take_the_nidp_services_place_after_it():
    runtime = (EXT / "runtime.py").read_text(encoding="utf-8")
    assert runtime.index("install_nidp()") < runtime.index("install_pula_form_updates()")
    pula = (PULA / "ingest.py").read_text(encoding="utf-8")
    assert "class PulaIngestService(NidpIngestService)" in pula
    # A form's update is saved on the form, with no change request; only a registered farmer's
    # update is made one (save_change_request).
    on_form = pula[pula.index("async def save_on_form("):pula.index("\nTAB_SQL")]
    assert "create_change_request" not in on_form
    registered = pula[pula.index("async def save_change_request("):pula.index("class PulaIngestService")]
    assert "create_change_request(" in registered and "created_by=PULA_ACTOR" in registered
