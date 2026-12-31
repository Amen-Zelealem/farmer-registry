"""The farmer-connector-definitions release: declared Farmer connector definitions, applied like crop and livestock."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import ssl
import subprocess
from unittest.mock import Mock

import certifi
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "helm/farmer-connector-definitions"
IMAGE = "379220350808.dkr.ecr.ap-south-1.amazonaws.com/openg2p/farmer-registry/registry-connector:t@sha256:" + "a" * 64
# sha256 of ci/connector/chart/files/apply_definitions.py on livestock-registry develop (7e2729a), which is also
# ci/deploy/connector-chart/files/apply_definitions.py on cropsown-regsitry develop. Change all three together.
APPLY_DEFINITIONS_SHA256 = "ec520a7a0832d2eabb98d98e9634936a8de8c1edf1b983c3e595fb41e9db0587"
needs_helm = pytest.mark.skipif(not shutil.which("helm"), reason="Helm required")


def test_apply_definitions_is_the_crop_and_livestock_script():
    content = (CHART / "files/apply_definitions.py").read_bytes()
    assert b"\r" not in content
    assert hashlib.sha256(content).hexdigest() == APPLY_DEFINITIONS_SHA256


def test_kubernetes_secret_request_verifies_tls(tmp_path, monkeypatch):
    shutil.copyfile(certifi.where(), tmp_path / "ca.crt")
    (tmp_path / "token").write_text("test-token")
    read_client_secret = runpy.run_path(str(CHART / "files/apply_definitions.py"))["read_client_secret"]
    monkeypatch.setitem(read_client_secret.__globals__, "SA_DIR", str(tmp_path))
    request = Mock(return_value=(200, {"data": {"test-key": "Zml4dHVyZQ=="}}))
    monkeypatch.setitem(read_client_secret.__globals__, "http", request)

    assert read_client_secret({"clientSecret": {"namespace": "test", "name": "test", "key": "test-key"}}) == "fixture"

    assert request.call_args.args == ("GET", "https://kubernetes.default.svc/api/v1/namespaces/test/secrets/test")
    context = request.call_args.kwargs["context"]
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.check_hostname
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.cert_store_stats()["x509_ca"] > 0


@pytest.mark.parametrize("environment", ["dev", "staging"])
def test_environment_definitions_name_secrets_only(environment):
    values = yaml.safe_load((ROOT / f"helm/environments/{environment}/farmer-connector-definitions.yaml").read_text())
    assert values["adminAuth"]["tokenUrl"].endswith("/realms/staff/protocol/openid-connect/token")
    odk, *more = values["definitions"]
    assert odk["name"] == "Farmer Registry - ODK Central Ingestion"
    assert [d["source_config"]["project_id"] for d in values["definitions"]] == ([1, 7] if environment == "dev" else [1, 1])
    assert [d["source_config"]["form_id"] for d in values["definitions"]] == ["farmer_profile", "farmer_profile_test"]
    for extra in more:
        assert extra["data_model_mnemonic"] == odk["data_model_mnemonic"]
        assert extra["source_config"]["base_url"] == odk["source_config"]["base_url"]
        assert set(extra) & {"webhook_secret", "auth_secret_json"} == set()
    assert set(odk) & {"webhook_secret", "auth_secret_json"} == set()
    for ref in odk["auth_secret_from"].values():
        assert set(ref) == {"secret", "key"}
    host = {"dev": "https://odk-central.development.oanstaging.com", "staging": "https://odk-central.qa.oanstaging.com"}
    assert odk["source_config"]["base_url"] == host[environment]
    assert odk["source_config"]["form_id"] == "farmer_profile"


def test_prod_definition_polls_atis_odk_central_farmer_profile_form():
    values = yaml.safe_load((ROOT / "helm/environments/prod/farmer-connector-definitions.yaml").read_text())
    assert values["adminAuth"]["tokenUrl"] == "https://keycloak-oan.ati.gov.et/realms/staff/protocol/openid-connect/token"
    (odk,) = values["definitions"]
    assert odk["name"] == "Farmer Registry - ODK Central Ingestion"
    assert odk["data_model_mnemonic"] == "ODK_TO_FARMER_INTAKE" and odk["g2p_sender_id"] == "farmer-partner"
    source = odk["source_config"]
    assert (source["base_url"], source["project_id"], source["form_id"]) == ("https://odk-dashboard-fp.ati.gov.et", 1, "farmer_profile")
    assert source["target_url"] == "http://farmer-registry-partner-api:8000/partner/ingest_data"
    assert set(odk) & {"webhook_secret", "auth_secret_json"} == set()
    assert odk["auth_secret_from"] == {"email": {"secret": "farmer-odk-central-credentials", "key": "email"},
                                       "password": {"secret": "farmer-odk-central-credentials", "key": "password"}}


def test_staging_definitions_include_both_odk_forms_by_exact_identity():
    values = yaml.safe_load((ROOT / "helm/environments/staging/farmer-connector-definitions.yaml").read_text())
    rows = {definition["name"]: definition for definition in values["definitions"]}
    assert set(rows) == {
        "Farmer Registry - ODK Central Ingestion",
        "Farmer Registry - ODK Central Ingestion (Gen1 form)",
    }
    expected = {
        "Farmer Registry - ODK Central Ingestion": ("farmer_profile", 1, False),
        "Farmer Registry - ODK Central Ingestion (Gen1 form)": ("farmer_profile_test", 1, False),
    }
    for name, (form_id, project_id, paused) in expected.items():
        definition = rows[name]
        assert definition["name"] == name
        assert definition["source_config"]["form_id"] == form_id
        assert definition["source_config"]["project_id"] == project_id
        assert definition["paused"] is paused


def test_gen1_definition_polls_the_form_published_in_project_7():
    values = yaml.safe_load((ROOT / "helm/environments/dev/farmer-connector-definitions.yaml").read_text())
    gen1 = next(d for d in values["definitions"] if d["source_config"]["project_id"] == 7)
    assert gen1["source_config"]["form_id"] == "farmer_profile_test"


def test_odk_definition_polls_on_both_environments():
    # Staging was paused until its Master Data served the ETH-OAN pack geography; the cutover is done.
    for environment in ("dev", "staging", "prod"):
        values = yaml.safe_load((ROOT / f"helm/environments/{environment}/farmer-connector-definitions.yaml").read_text())
        assert all(d.get("paused", False) is False for d in values["definitions"])


def render(environment, *extra):
    return subprocess.run(["helm", "template", "farmer-connector-definitions", str(CHART), "-n", "farmer",
                           "-f", str(ROOT / f"helm/environments/{environment}/farmer-connector-definitions.yaml"),
                           *extra], capture_output=True, text=True, timeout=60)


@needs_helm
@pytest.mark.parametrize("environment", ["dev", "staging", "prod"])
def test_chart_renders_the_hook_with_the_running_connector_image(environment):
    result = render(environment, "--set-string", "image=" + IMAGE)
    assert result.returncode == 0, result.stderr
    items = {(d["kind"], d["metadata"]["name"]): d for d in yaml.safe_load_all(result.stdout) if d}
    assert set(items) == {("ServiceAccount", "farmer-registry-connector-definitions"),
                          ("ConfigMap", "farmer-registry-connector-definitions"),
                          ("Job", "farmer-registry-connector-definitions")}
    job = items["Job", "farmer-registry-connector-definitions"]
    assert job["metadata"]["annotations"]["helm.sh/hook"] == "post-install,post-upgrade"
    pod = job["spec"]["template"]["spec"]
    assert pod["serviceAccountName"] == "farmer-registry-connector-definitions"
    (container,) = pod["containers"]
    assert container["image"] == IMAGE
    env = {e["name"]: e for e in container["env"]}
    count = len(yaml.safe_load((ROOT / f"helm/environments/{environment}/farmer-connector-definitions.yaml").read_text())["definitions"])
    secrets = {f"CD_{i}_AUTH_{field}" for i in range(count) for field in ("EMAIL", "PASSWORD")}
    assert set(env) == {"CD_CONFIG"} | secrets
    assert all("value" not in env[name] for name in secrets)
    config = items["ConfigMap", "farmer-registry-connector-definitions"]["data"]
    assert config["apply_definitions.py"].strip() == (CHART / "files/apply_definitions.py").read_text().strip()
    declared = json.loads(config["definitions.json"])
    assert declared["apiBase"] == "http://farmer-registry-connector-api.farmer.svc.cluster.local:80"
    assert declared["adminAuth"]["clientSecret"] == {"namespace": "commons", "name": "registry-connector", "key": "client_secret"}


@needs_helm
def test_chart_refuses_to_render_without_an_image():
    result = render("dev")
    assert result.returncode != 0
    assert "image is required" in result.stderr


def test_both_pipelines_apply_the_definitions_after_the_services_deploy():
    for environment in ("dev", "staging"):
        pipeline = (ROOT / f"ci/pipelines/{environment}.groovy").read_text()
        services = pipeline.index("run-container.sh deploy")
        definitions = pipeline.rindex(f"bash ci/deploy/connector-definitions.sh {environment}")
        assert services < definitions


def test_a_main_build_installs_the_prod_connector_then_applies_the_definitions():
    """Prod has no services deploy: after the registry deploy, the main build brings up oan-helm's ATI connector release
    and then applies the declared definitions, on the controller with the prod kubeconfig."""
    pipeline = (ROOT / "ci/pipelines/main.groovy").read_text()
    stage = pipeline.split("stage('Connector prod')", 1)[1].split("stage('Publish chart')", 1)[0]
    assert pipeline.index("stage('Deploy prod')") < pipeline.index("stage('Connector prod')")
    assert "agent { label 'ati-prod-deploy' }" in stage and "credentialsId: 'prod-farmer-kubeconfig'" in stage
    assert stage.index("bash ci/deploy/connector-prod.sh") < stage.index("bash ci/deploy/connector-definitions.sh prod")
    assert "catchError(buildResult: 'UNSTABLE'" in stage
    script = (ROOT / "ci/deploy/connector-prod.sh").read_text()
    assert "source ci/deploy/prod-common.sh" in script and "check_cluster" in script
    assert "environments/ati/install/farmer-connector.sh" in script
    definitions = (ROOT / "ci/deploy/connector-definitions.sh").read_text()
    prod = definitions.split('if [[ "$environment" == prod ]]; then', 1)[1].split("fi", 1)[0]
    assert "source ci/deploy/prod-common.sh" in prod and "check_cluster" in prod


def test_a_staging_promotion_applies_the_definitions():
    """A merge into staging only promotes (the services deploy is an operator action), so the promote stage
    applies the declared definitions itself, after the registry is promoted."""
    pipeline = (ROOT / "ci/pipelines/staging.groovy").read_text()
    promote = pipeline.index("stage('Promote and deploy')")
    registry_deploy = pipeline.index("stage('Deploy (registry)')")
    stage = pipeline[promote:registry_deploy]
    assert stage.index("bash ci/deploy/promote-staging.sh") < stage.index("bash ci/deploy/connector-definitions.sh staging")
