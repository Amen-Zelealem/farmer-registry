"""The farmer-profile topic is switched on by a chart value that is off by default."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "helm/openg2p-farmer-registry"
SEED = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension/meta_data/registry-outbound-messages-templates/outgoing_topics.sql"


def test_off_by_default_and_targets_the_seeded_topic():
    assert yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))["farmerProfileNotice"] == {"enabled": False}
    template = (CHART / "templates/farmer-profile-notice.yaml").read_text(encoding="utf-8")
    assert template.startswith("{{- if .Values.farmerProfileNotice.enabled }}")
    assert "'farmer_registry_farmer_profile_v1_topic'" in template
    assert "('farmer_registry_farmer_profile_v1_topic'" in SEED.read_text(encoding="utf-8")
