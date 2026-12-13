"""Environment dispatch and credentials must not cross the dev/staging/prod boundaries."""
import copy
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("delivery_environments", ROOT / "ci/environments.py")
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


@pytest.mark.parametrize("environment,namespace", [("dev", "farmer"), ("staging", "farmer"), ("prod", "farmer")])
def test_existing_environment_requires_matching_namespace_and_hostname(environment, namespace):
    config = delivery.configuration(environment)
    status = {"name": "farmer-registry", "namespace": namespace, "info": {"status": "deployed"}}
    values = {"global": {"registryHostname": config["registryHostname"]}}
    delivery.validate_release(environment, status, values)
    for field, value in [("namespace", "commons"), ("namespace", "far" if namespace == "farmer" else "farmer"), ("name", "other")]:
        altered = copy.deepcopy(status)
        altered[field] = value
        with pytest.raises(ValueError):
            delivery.validate_release(environment, altered, values)
    other = "staging" if environment == "dev" else "dev"
    with pytest.raises(ValueError):
        delivery.validate_release(environment, status, {"global": {"registryHostname": delivery.configuration(other)["registryHostname"]}})


def test_prod_shares_no_cluster_or_credential_with_dev_or_staging():
    prod = delivery.configuration("prod")
    for other in ("dev", "staging"):
        config = delivery.configuration(other)
        assert prod["kubeconfigCredential"] != config["kubeconfigCredential"]
        assert not set(prod["apiServers"]) & set(config["apiServers"])
    context = {"clusters": [{"cluster": {"server": delivery.configuration("staging")["apiServers"][0]}}]}
    with pytest.raises(ValueError):
        delivery.validate_cluster("prod", "prod-farmer-kubeconfig", context)


def test_prod_release_values_may_write_the_hostname_from_the_base_domain():
    # oan-helm's environments/ati writes every host as <name>-oan.{{ .Values.global.baseDomain }}.
    status = {"name": "farmer-registry", "namespace": "farmer", "info": {"status": "deployed"}}
    templated = {"global": {"baseDomain": "ati.gov.et", "registryHostname": "farmer-registry-oan.{{ .Values.global.baseDomain }}"}}
    delivery.validate_release("prod", status, templated)
    with pytest.raises(ValueError):
        delivery.validate_release("prod", status, {"global": {**templated["global"], "baseDomain": "qa.oanstaging.com"}})

def test_staging_promotes_automatically_and_keeps_the_rehearsed_manual_actions():
    pipeline = (ROOT / "ci/pipelines/staging.groovy").read_text(encoding="utf-8")
    # The one build option is LOAD_SAMPLE_DATA, default off; any other parameter is refused.
    assert pipeline.count("booleanParam(") == 1 and "choice(name" not in pipeline and "string(name" not in pipeline
    assert "booleanParam(name: 'LOAD_SAMPLE_DATA', defaultValue: false" in pipeline and "params." not in pipeline
    assert "env.DELIVERY_ACTION ?: 'promote'" in pipeline
    operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
    for action in ("fresh-install", "validate-only", "deploy-with-services"):
        assert "'" + action + "'" in operator
    assert "submitter: 'admin'" in operator
    assert "HELM_NAMESPACE = 'farmer'" in pipeline and "label 'oan-ci-deploy'" in pipeline
    assert "staging-farmer-kubeconfig" in pipeline and "ci/deploy/fresh-install-staging.sh" in pipeline
    assert "env.BRANCH_NAME != 'staging' || env.CHANGE_ID" in pipeline
    assert "staging-farmer-rehearsal" in pipeline
    assert "ci/deploy/deploy-rc.sh" in pipeline
    assert "staging-legacy" not in pipeline
    assert "ci/deploy/promote-staging.sh" in pipeline and "oan-helm-fork-token" in pipeline
    assert "ci/deploy/deploy-dev.sh" not in pipeline
    assert "connector_cutover" not in pipeline
    shell = (ROOT / "ci/deploy/deploy-rc.sh").read_text(encoding="utf-8")
    assert "helm upgrade --install" not in shell
    assert "guard cutover" in shell
    assert "dev:farmer" in shell and "staging:farmer" in shell and "staging:far)" not in shell


def test_staging_binds_backup_credentials_only_for_evidence_that_is_not_a_first_install():
    pipeline = (ROOT / "ci/pipelines/staging.groovy").read_text(encoding="utf-8")
    first, other = pipeline.split("if (firstInstall) {")[1].split("} else if (env.EFFECTIVE_ACTION == 'fresh-install') {")
    assert "staging-farmer-backup" not in first and "runRegistry('ci/deploy/fresh-install-staging.sh')" in first
    assert "staging-farmer-backup-ssh" in other and "staging-farmer-backup-target" in other
    assert "first-install" in pipeline.split("def firstInstall")[1][:300]


def test_staging_contract_is_the_oan_install_beside_the_legacy_release():
    staging = delivery.configuration("staging")
    assert (staging["namespace"], staging["release"], staging["platform"]) == ("farmer", "farmer-registry", "1.2.2-rc.614")
    assert staging["registryHostname"] == "farmer-registry.qa.oanstaging.com"
    assert staging["staffIssuer"] == "https://keycloak.qa.oanstaging.com/realms/staff"
    assert (staging["registryDatabase"], staging["idGeneratorDatabase"], staging["connectorDatabase"]) == (
        "farmer_registry", "farmer_registry_idgen", "farmer_connector_v2")
    assert staging["apiServers"] == ["https://10.0.1.212:6443", "https://52.66.116.220:6443"]
    legacy = delivery.configuration("staging-legacy")
    assert legacy["namespace"] == "far" and legacy["registryDatabase"].endswith("_far")
    assert delivery.namespace("staging") != delivery.namespace("staging-legacy")


def test_staging_contract_must_match_the_pinned_platform():
    import json
    pin = json.loads((ROOT / "ci/deploy/oan-chart-staging.json").read_text(encoding="utf-8"))
    contract = delivery.configuration("staging")
    assert (pin["environment"], pin["namespace"], pin["release"], pin["platformVersion"]) == (
        "staging", contract["namespace"], contract["release"], contract["platform"])


def test_prod_deploys_only_from_main_by_an_approved_operator_action_on_the_controller():
    operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
    for action in ("prod-dry-run", "prod-deploy"):
        assert "'" + action + "'" in operator
    assert "env.BRANCH_NAME == 'main' ? ['prod-dry-run', 'prod-deploy']" in operator
    assert "submitter: 'admin'" in operator
    prod = (ROOT / "ci/pipelines/prod.groovy").read_text(encoding="utf-8")
    # ATI allows only the controller's address: the stage runs on the built-in node's label, never on an agent.
    assert "node('ati-prod-deploy')" in prod and "node('oan-ci-deploy" not in prod and "label 'oan-ci-deploy" not in prod
    assert "credentialsId: 'prod-farmer-kubeconfig'" in prod
    script = (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8")
    assert "export DELIVERY_ENVIRONMENT=prod HELM_NAMESPACE=farmer HELM_RELEASE=farmer-registry" in script
    for step in ("validate_cluster", "oan_chart.py verify", "oan_chart.py values-files prod", "require-current prod",
                 "hosts-check.sh", "--atomic"):
        assert step in script, step
    # The prod layers, in the order staging applies its own, after oan-helm's ATI values.
    assert script.index("farmer-location") < script.index("farmer-dci-signing") < script.index("farmer-identity")
