"""Safety properties for upgrading the existing dev release."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("deployment", ROOT / "ci/deploy/deployment.py")
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)
ECR = "379220350808.dkr.ecr.ap-south-1.amazonaws.com"
TAG = "0.0.0-develop.42"
COMMIT = "abcdef012345" + "a" * 28


def helm_status(state="deployed", revision=5):
    return {"name": "farmer-registry", "namespace": "farmer", "version": revision,
            "info": {"status": state}}


@pytest.mark.parametrize("log,expected", [
    ('Error: post-upgrade hooks failed: job farmer-registry-db-seed failed: BackoffLimitExceeded', 'retries'),
    ('Error: timed out waiting for the condition', 'timed out'),
    ('Error: ImagePullBackOff password=private-value', 'pull its image'),
    ('Error: cannot patch deployment; password: private-value', 'resource update'),
    ('Error: unexpected token=private-value', 'unclassified'),
    ('manifest line password: private-value\nError: x', 'unclassified'),
])
def test_helm_failure_diagnostics_do_not_echo_private_output(log, expected):
    result = ' '.join(deployment.upgrade_diagnostic(log))
    assert expected in result
    assert 'private-value' not in result


@pytest.mark.parametrize("log,said", [
    ('Error: UPGRADE FAILED: execution error at (c/templates/secret.yaml:4:3): db.password: "p" is required',
     'execution error at (c/templates/secret.yaml:4:3): db.password: *** is required'),
    ('Error: x {"client_secret": "p", "PGPASSWORD=p"}', '"client_secret": ***'),
    ('Error: x postgres://user:p@db:5432/x', 'postgres://***@db:5432/x'),
    ('Error: x Authorization: Bearer p', 'Authorization: ***'),
    ('Error: x eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9pppp', 'Error: x ***'),
])
def test_helm_error_line_is_given_with_secrets_masked(log, said):
    result = deployment.upgrade_diagnostic(log)
    assert result[-1].startswith('Helm said: Error:')
    assert said in result[-1]
    assert not any(part in result[-1] for part in ('"p"', ':p@', 'Bearer p', 'eyJhbGci', '=p"'))


@pytest.mark.parametrize("log,expected", [
    ('Error: UPGRADE FAILED: template: c/templates/a.yaml:12:3: executing "x" at <.Values.y>: nil pointer', 'render'),
    ("Error: values don't meet the specifications of the schema(s)", 'schema'),
    ('Error: UPGRADE FAILED: unable to build kubernetes objects from release manifest: error validating data', 'not valid Kubernetes'),
    ('Error: UPGRADE FAILED: Secret "s" in namespace "farmer" exists and cannot be imported into the current release',
     'owned outside'),
    ('Error: found in Chart.yaml, but missing in charts/ directory: postgres-init', 'dependency'),
    ('Error: UPGRADE FAILED: admission webhook "v.k" denied the request', 'webhook'),
])
def test_render_and_validation_failures_are_classified(log, expected):
    assert expected in deployment.upgrade_diagnostic(log)[0]


def test_the_connector_render_error_shows_the_failing_value():
    # Build 208's error, whole: at 300 characters it stopped before the field that was nil.
    log = ('Error: template: openg2p-connector/templates/worker-deployment.yaml:48:16: executing '
           '"openg2p-connector/templates/worker-deployment.yaml" at <include "openg2p-connector.commonEnv" .>: '
           'error calling include: template: openg2p-connector/templates/_helpers.tpl:67:14: executing '
           '"openg2p-connector.commonEnv" at <.Values.oanSigning.enabled>: nil pointer evaluating interface {}.enabled')
    result = deployment.upgrade_diagnostic(log)
    assert 'render' in result[0]
    assert result[-1].endswith('<.Values.oanSigning.enabled>: nil pointer evaluating interface {}.enabled')


def test_only_the_first_error_line_is_given_and_it_is_cut():
    result = deployment.upgrade_diagnostic('Error: ' + 'a ' * 400 + '\nError: second')
    assert len(result[-1]) > len('Helm said: ') + 300  # a nested template error keeps its tail
    assert len(result[-1]) <= len('Helm said: ') + 601 and 'second' not in result[-1]


@pytest.mark.parametrize("state", ["deployed", "failed"])
def test_release_accepts_stable_upgrade_states(state):
    assert deployment.release_status(helm_status(state)) == state


@pytest.mark.parametrize("state", ["pending-install", "pending-upgrade", "pending-rollback",
                                  "uninstalling", "uninstalled", "superseded", "unknown", None])
def test_release_blocks_unstable_or_missing_state(state):
    with pytest.raises(ValueError, match="resolve Helm state"):
        deployment.release_status(helm_status(state))


@pytest.mark.parametrize("key,value", [("name", "other"), ("namespace", "commons"),
                                     ("version", 0), ("version", None), ("version", True)])
def test_release_identity_and_revision_required(key, value):
    status = helm_status()
    status[key] = value
    with pytest.raises(ValueError):
        deployment.release_status(status)


def test_failed_release_is_not_successful_completion():
    with pytest.raises(ValueError):
        deployment.release_status(helm_status("failed"), require_deployed=True)
    assert deployment.release_status(helm_status(), require_deployed=True) == "deployed"


@pytest.mark.parametrize("current", [helm_status("failed", 6), helm_status("deployed", 5),
                                   helm_status("pending-upgrade", 6)])
def test_release_changes_during_preflight_are_rejected(current):
    with pytest.raises(ValueError):
        deployment.unchanged_release(helm_status("failed"), current)


def test_unchanged_failed_release_can_proceed_to_upgrade():
    deployment.unchanged_release(helm_status("failed"), helm_status("failed"))


@pytest.mark.parametrize("state,mode", [("deployed", "normal"), ("failed", "recovery")])
def test_upgrade_mode_stdout_is_safe_for_shell_capture(tmp_path, monkeypatch, capsys, state, mode):
    status = tmp_path / "status.json"
    status.write_text(json.dumps(helm_status(state)), encoding="utf-8")
    monkeypatch.setattr(deployment.sys, "argv", ["deployment.py", "upgrade-mode", str(status)])
    deployment.main()
    assert capsys.readouterr().out == mode + "\n"


def workload(kind, suffix, image, env=None):
    return {"kind": kind, "metadata": {"name": "farmer-registry-" + suffix},
            "spec": {"selector": {"matchLabels": {"app": suffix}}, "template": {"spec": {
                "containers": [{"name": "app", "image": image, "env": env or []}]}}}}


@pytest.fixture
def release():
    before = [workload("Deployment", "staff-portal-api", "old/staff-api:previous", [
        {"name": "REGISTRY_STAFF_PORTAL_API_DB_HOSTNAME", "value": "commons-postgresql.commons.svc.cluster.local"},
        {"name": "REGISTRY_STAFF_PORTAL_API_DB_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "farmer-registry", "key": "farmer-registry-db-user"}}},
    ]), workload("Deployment", "celery-worker", "old/celery:previous", [
        {"name": "REGISTRY_CELERY_WORKERS_AWE_BASE_URL", "value": "http://commons-services-awe"},
        {"name": "REGISTRY_CELERY_WORKERS_AWE_CLIENT_SECRET", "valueFrom": {"secretKeyRef": {"name": "farmer-registry-staff-portal", "key": "client_secret"}}},
    ]), workload("Deployment", "dashboard-api", "independent/dashboard:existing"),
        {"kind": "VirtualService", "metadata": {"name": "farmer-registry-staff-portal-ui"},
         "spec": {"hosts": ["registry.farmer-dev.oanstaging.com"], "gateways": ["internal"]}}]
    after = copy.deepcopy(before)
    existing = {(d["kind"], d["metadata"]["name"]): d for d in after}
    for _, (kind, suffix, image) in deployment.COMPONENTS.items():
        key = (kind, "farmer-registry-" + suffix)
        if key not in existing:
            existing[key] = workload(kind, suffix, "")
            after.append(existing[key])
            if kind != 'Job':
                previous = copy.deepcopy(existing[key])
                deployment.pod(previous)['containers'][0]['image'] = 'old/' + image + ':previous'
                before.append(previous)
        deployment.pod(existing[key])["containers"][0]["image"] = f"{ECR}/{deployment.image_names.repository(image)}:{TAG}"
    for doc in after:
        suffix = doc["metadata"]["name"].removeprefix("farmer-registry-")
        env = deployment.pod(doc)["containers"][0]["env"] if deployment.pod(doc).get("containers") else []
        env.extend({"name": name, "value": value} for name, value in {**deployment.location_env(suffix), **deployment.outgestion_env(suffix),
                                                               **deployment.object_store_env(suffix)}.items())
        env.extend(deployment.env_entry(name, value) for name, value in deployment.master_data_env(suffix).items())
    return before, after


def test_safe_existing_release_upgrade(release):
    deployment.validate(*release, ECR, TAG)


def test_new_hook_resources_are_accepted_but_new_persistent_ones_need_a_baseline(release):
    before, after = release
    for kind in ('ConfigMap', 'ServiceAccount', 'Role', 'RoleBinding'):
        after.append({'kind': kind, 'metadata': {'name': 'farmer-registry-registrant-auth',
                      'annotations': {'helm.sh/hook': 'post-install,post-upgrade'}}})
    deployment.validate(before, after, ECR, TAG)
    persistent = {'kind': 'ConfigMap', 'metadata': {'name': 'farmer-registry-new-settings'}, 'data': {'a': '1'}}
    after.append(copy.deepcopy(persistent))
    with pytest.raises(ValueError, match='Unexpected persistent resource'):
        deployment.validate(before, after, ECR, TAG)
    before.append(persistent)
    deployment.validate(before, after, ECR, TAG)


def test_identity_migration_requires_explicit_allowlist_and_keeps_other_settings(release):
    before, after = release
    for doc in after:
        suffix = doc["metadata"]["name"].removeprefix("farmer-registry-")
        env = deployment.pod(doc)["containers"][0]["env"] if deployment.pod(doc).get("containers") else []
        for name, value in deployment.identity_env(suffix).items():
            env[:] = [e for e in env if e["name"] != name]
            env.append(deployment.env_entry(name, value))
    deployment.validate(before, after, ECR, TAG, migrate_identity=True)
    # Secret references remain subject to the original preservation rules.
    deployment.pod(after[0])["containers"][0]["env"][1]["valueFrom"]["secretKeyRef"]["name"] = "wrong"
    with pytest.raises(ValueError, match="Secret reference"):
        deployment.validate(before, after, ECR, TAG, migrate_identity=True)


def test_identity_migration_missing_worker_configuration_is_rejected(release):
    with pytest.raises(ValueError, match="Identity migration was not rendered"):
        deployment.validate(*release, ECR, TAG, migrate_identity=True)


def test_identity_values_are_applied_only_when_requested(release):
    values = {"global": {"registryHostname": "registry.farmer-dev.oanstaging.com"}}
    default = deployment.prepare(values, release[0], ECR, TAG)
    assert "keycloakBaseUrl" not in default["global"]
    result = deployment.prepare(values, release[0], ECR, TAG, migrate_identity=True)
    assert result["global"]["keycloakRealm"] == "staff"
    assert result["global"]["keycloakBaseUrl"] == "https://keycloak.development.oanstaging.com"
    assert result["registry"]["staffUi"]["envVars"]["IAM_URL"] == "https://staff-iam.development.oanstaging.com"


def test_registry_provenance_rejects_wrong_or_missing_image_digest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "service-outcomes/registry-images.tsv"
    path.parent.mkdir()
    commit = COMMIT
    names = {c[2] for c in deployment.COMPONENTS.values()}
    lines = [f"{name}\t{ECR}/{deployment.image_names.repository(name)}:{TAG}\tsha256:{'b' * 64}" for name in sorted(names)]
    path.write_text("\n".join(lines))
    assert set(deployment.registry_provenance(ECR, TAG, commit)) == names
    path.write_text("\n".join(lines[:-1]))
    with pytest.raises(ValueError, match="Missing"):
        deployment.registry_provenance(ECR, TAG, commit)
    # The names before eoan, or a commit12 tag, are not this build's images.
    path.write_text("\n".join(line.replace(deployment.image_names.repository("celery"), "openg2p/farmer-registry/celery")
                              for line in lines))
    with pytest.raises(ValueError, match="Invalid"):
        deployment.registry_provenance(ECR, TAG, commit)
    path.write_text("\n".join(line.replace(TAG, "abcdef012345") for line in lines))
    with pytest.raises(ValueError, match="Invalid"):
        deployment.registry_provenance(ECR, "abcdef012345", commit)


def test_prepare_uses_dev_config_and_keeps_awe_secret_refs_and_dashboard_image(release):
    values = {"global": {"registryHostname": "registry.farmer-dev.oanstaging.com"},
              "dashboardApi": {"image": {"tag": "existing"}},
              "registry": {"staffUi": {"envVars": {"COOKIE_DOMAIN": ".development.oanstaging.com"}},
                           "celeryWorker": {"envVars": {"REGISTRY_CELERY_WORKERS_AWE_BASE_URL": "http://reviewed-awe"}}}}
    result = deployment.prepare(values, release[0], ECR, TAG)
    assert "envVarsFrom" not in values["registry"]["celeryWorker"], "Must not mutate source values"
    worker = result["registry"]["celeryWorker"]
    assert worker["envVars"]["REGISTRY_CELERY_WORKERS_AWE_BASE_URL"] == "http://reviewed-awe"
    assert worker["envVarsFrom"]["REGISTRY_CELERY_WORKERS_AWE_CLIENT_SECRET"]["secretKeyRef"]["key"] == "client_secret"
    assert result['dashboardApi']['image'] == {'repository': 'independent/dashboard', 'tag': 'existing', 'digest': None}
    assert result["registry"]["staffUi"]["envVars"]["COOKIE_DOMAIN"] == ".development.oanstaging.com"
    assert result["registry"]["dbSeed"]["loadSampleData"] is True  # sample farmers on New Dev, as Crop and Livestock
    assert result["registry"]["dbSeed"]["loadImages"] is False
    assert result["registry"]["sanity"]["runE2e"] is False
    assert result["analytics"]["reportingViews"]["generate"] is False


REFERENCE = "REGISTRY_CORE_APPLICATION_REFERENCE_FORMAT"


@pytest.mark.parametrize("suffix", ["staff-portal-api", "partner-api", "celery-worker"])
def test_an_empty_installed_reference_format_may_be_filled(release, suffix):
    before, after = release
    for documents, entry in ((before, {"name": REFERENCE}),
                             (after, {"name": REFERENCE, "value": "{DATE:%Y%b%d|upper}-{SECONDS:5}{RAND:6}"})):
        for doc in documents:
            if doc["kind"] == "Deployment" and doc["metadata"]["name"] == "farmer-registry-" + suffix:
                deployment.pod(doc)["containers"][0]["env"].append(entry)
    deployment.validate(before, after, ECR, TAG)


@pytest.mark.parametrize("hostname", [
    "registry.farmer-dev.oanstaging.com",
    "farmer-registry.development.oanstaging.com",
    "farmer-registry.development.oanstaging.com",
])
def test_dev_hostnames_are_accepted(release, hostname):
    values = {"global": {"registryHostname": hostname}}
    assert deployment.prepare(values, release[0], ECR, TAG)["global"]["registryHostname"] == hostname


def test_wrong_environment_is_rejected(release):
    with pytest.raises(ValueError, match="verified dev Registry hostname"):
        deployment.prepare({"global": {"registryHostname": "registry.production.example"}}, release[0], ECR, TAG)


def test_dev_configuration_replaces_installed_notification_values(release):
    before, after = release
    stale = {"NOTIFICATION_ENABLED": "true", "NOTIFICATION_PROVIDER_URL": "http://old-notifier"}
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"},
              "registry": {component: {"envVars": dict.fromkeys(names, "")}
                           for component, names in deployment.NOTIFICATION_ENV.items()}}
    for component, names in deployment.NOTIFICATION_ENV.items():
        kind, suffix, _ = deployment.COMPONENTS[component]
        configured = values["registry"][component]["envVars"]
        if "NOTIFICATION_ENABLED" in configured:
            configured["NOTIFICATION_ENABLED"] = "false"
        previous = deployment.index(before)[(kind, deployment.RELEASE + "-" + suffix)]
        current = deployment.index(after)[(kind, deployment.RELEASE + "-" + suffix)]
        deployment.pod(previous)["containers"][0]["env"].extend(
            deployment.env_entry(name, stale.get(name, "http://old-notifier")) for name in names)
        deployment.pod(current)["containers"][0]["env"].extend(
            deployment.env_entry(name, configured[name]) for name in names)
    old_staff = deployment.pod(before[0])["containers"][0]["env"]
    old_staff.append(deployment.env_entry("OBSOLETE_OVERRIDE", "old"))
    prepared = deployment.prepare(values, before, ECR, TAG)
    assert prepared["registry"]["staffApi"]["envVars"]["NOTIFICATION_ENABLED"] == "false"
    assert prepared["registry"]["staffApi"]["envVars"]["NOTIFICATION_PROVIDER_URL"] == ""
    assert "OBSOLETE_OVERRIDE" not in prepared["registry"]["staffApi"]["envVars"]
    deployment.validate(before, after, ECR, TAG, values=prepared)
    staff = deployment.pod(after[0])["containers"][0]["env"]
    next(entry for entry in staff if entry["name"] == "NOTIFICATION_ENABLED")["value"] = "true"
    with pytest.raises(ValueError, match="notification setting did not render"):
        deployment.validate(before, after, ECR, TAG, values=prepared)


def test_dev_gateway_comes_from_configuration(release):
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"},
              "registry": {"staffUi": {"istio": {"virtualservice": {"gateway": "istio-system/development"}}}}}
    prepared = deployment.prepare(values, release[0], ECR, TAG)
    assert prepared["registry"]["staffUi"]["istio"]["virtualservice"]["gateway"] == "istio-system/development"


def test_dashboard_removal_is_rejected(release):
    before, after = release
    after[:] = [d for d in after if d["metadata"]["name"] != "farmer-registry-dashboard-api"]
    with pytest.raises(ValueError, match="remove"):
        deployment.validate(before, after, ECR, TAG)


@pytest.mark.parametrize("variable", ["REGISTRY_STAFF_PORTAL_API_DB_HOSTNAME", "REGISTRY_STAFF_PORTAL_API_DB_PASSWORD"])
def test_db_or_secret_change_is_rejected(release, variable):
    before, after = release
    env = deployment.pod(after[0])["containers"][0]["env"]
    next(e for e in env if e["name"] == variable)["value"] = "unexpected"
    with pytest.raises(ValueError, match="environment/Secret"):
        deployment.validate(before, after, ECR, TAG, values={"registry": {}})


def test_worker_awe_omission_is_rejected(release):
    before, after = release
    deployment.pod(after[1])["containers"][0]["env"] = []
    with pytest.raises(ValueError, match="AWE"):
        deployment.validate(before, after, ECR, TAG)


def test_browser_route_change_is_rejected(release):
    before, after = release
    after[3]["spec"]["hosts"] = ["placeholder.openg2p.org"]
    with pytest.raises(ValueError, match="ingress"):
        deployment.validate(before, after, ECR, TAG)


def test_connector_ownership_is_rejected(release):
    before, after = release
    after.append({"kind": "Service", "metadata": {"name": "farmer-connector-api"}, "spec": {}})
    with pytest.raises(ValueError, match="persistent resource|shared/connector"):
        deployment.validate(before, after, ECR, TAG)


def test_wrong_image_commit_is_rejected(release):
    before, after = release
    deployment.pod(after[0])["containers"][0]["image"] = "old/staff-api:previous"
    with pytest.raises(ValueError, match="commit image"):
        deployment.validate(before, after, ECR, TAG)


@pytest.mark.parametrize("loader", ["LOAD_GEO_DATA", "LOAD_IMAGES"])
def test_demo_seed_is_rejected(release, loader):
    before, after = release
    seed = next(d for d in after if d["metadata"]["name"] == "farmer-registry-db-seed")
    deployment.pod(seed)["containers"][0]["env"].append({"name": loader, "value": "true"})
    with pytest.raises(ValueError, match="loader"):
        deployment.validate(before, after, ECR, TAG)


def test_sample_loader_is_allowed_on_new_dev(release):
    # New Dev loads the sample farmers on every deploy (prepare sets dbSeed.loadSampleData there only)
    before, after = release
    seed = next(d for d in after if d["metadata"]["name"] == "farmer-registry-db-seed")
    deployment.pod(seed)["containers"][0]["env"].append({"name": "LOAD_SAMPLE_DATA", "value": "true"})
    deployment.validate(before, after, ECR, TAG)


def test_dashboard_image_is_not_silently_upgraded(release):
    before, after = release
    deployment.pod(after[2])["containers"][0]["image"] = "dashboard:new"
    with pytest.raises(ValueError, match="Dashboard image"):
        deployment.validate(before, after, ECR, TAG)


def test_dev_values_enable_registrant_authentication_with_the_dev_hosts(release):
    before, _ = release
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"}}
    result = deployment.prepare(values, before, ECR, TAG)
    assert result["registrantAuth"]["enabled"] is True
    assert result["registrantAuth"]["esignetBaseUrl"] == "https://esignet.development.oanstaging.com"
    assert result["registrantAuth"]["callbackUrl"].endswith("/registrant-auth/callback")
    staged = deployment.prepare(
        {"global": {"registryHostname": "farmer-registry.qa.oanstaging.com"}}, before, ECR, TAG,
        environment="staging", images={c: {"tag": TAG, "digest": "sha256:" + "b" * 64} for _, _, c in deployment.COMPONENTS.values()})
    assert staged["registrantAuth"]["enabled"] is True
    assert staged["registrantAuth"]["esignetBaseUrl"] == "https://esignet.qa.oanstaging.com"
    assert staged["registrantAuth"]["callbackUrl"] == "https://staff-farmer.qa.oanstaging.com/registrant-auth/callback"


def test_dev_values_sign_dci_responses_with_the_chart_generated_key(release):
    before, _ = release
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"}}
    result = deployment.prepare(values, before, ECR, TAG)
    assert result["dciSigning"] == {"enabled": True, "kid": "farmer-registry-dci-rsa"}
    partner = result["registry"]["partnerApi"]
    assert partner["envVars"]["REGISTRY_PARTNER_API_CRYPTO_SIGNING_KEY_KID"] == "farmer-registry-dci-rsa"
    assert partner["envVars"]["REGISTRY_PARTNER_API_CRYPTO_SIGNING_KEY_PATH"].startswith("/etc/dci-signing/")
    secret = partner["envVarsFrom"]["REGISTRY_PARTNER_API_CRYPTO_SIGNING_KEY_PASSWORD"]["secretKeyRef"]
    assert secret == {"name": "farmer-registry-dci-signing", "key": "password"}
    assert [v["secret"]["secretName"] for v in partner["extraVolumes"]] == ["farmer-registry-dci-signing"]
    assert all(m["readOnly"] for m in partner["extraVolumeMounts"])
    staged = deployment.prepare(
        {"global": {"registryHostname": "farmer-registry.qa.oanstaging.com"}}, before, ECR, TAG,
        environment="staging", images={c: {"tag": TAG, "digest": "sha256:" + "b" * 64} for _, _, c in deployment.COMPONENTS.values()})
    assert staged["dciSigning"] == {"enabled": True, "kid": "farmer-registry-dci-rsa"}
    assert staged["registry"]["partnerApi"]["envVars"]["REGISTRY_PARTNER_API_CRYPTO_SIGNING_KEY_PATH"].startswith("/etc/dci-signing/")


def test_both_environments_keep_their_own_ecr_pull_secret(release):
    before, _ = release
    wanted = {"enabled": True, "registry": "379220350808.dkr.ecr.ap-south-1.amazonaws.com", "serviceAccounts": ["default"]}
    dev = deployment.prepare({"global": {"registryHostname": "farmer-registry.development.oanstaging.com"}}, before, ECR, TAG)
    assert dev["ecrPullSecret"] == wanted
    staged = deployment.prepare(
        {"global": {"registryHostname": "farmer-registry.qa.oanstaging.com"}}, before, ECR, TAG,
        environment="staging", images={c: {"tag": TAG, "digest": "sha256:" + "b" * 64} for _, _, c in deployment.COMPONENTS.values()})
    assert staged["ecrPullSecret"] == wanted


def test_the_ecr_refresher_is_a_reviewed_new_resource(release):
    before, after = release
    for kind in ('ServiceAccount', 'Role', 'RoleBinding', 'CronJob'):
        after.append({'kind': kind, 'metadata': {'name': 'farmer-registry-ecr-refresh'}})
    deployment.validate(before, after, ECR, TAG)
    after.append({'kind': 'CronJob', 'metadata': {'name': 'farmer-registry-other-job'}})
    with pytest.raises(ValueError, match='Unexpected persistent resource'):
        deployment.validate(before, after, ECR, TAG)


def test_first_eoan_deploy_replaces_the_installed_images_of_the_names_before_eoan(release):
    # New Dev still runs openg2p/farmer-registry/<image>:<commit12>; this build moves every component to its eoan
    # repository. Those are built images being replaced, not an optional component's image changing.
    before, after = release
    digest = "sha256:" + "b" * 64
    images = {c: {"tag": TAG, "digest": digest} for _, _, c in deployment.COMPONENTS.values()}
    installed = {(d["kind"], d["metadata"]["name"]): d for d in before}
    for _, (kind, suffix, image) in deployment.COMPONENTS.items():
        key = (kind, "farmer-registry-" + suffix)
        if key in installed:
            deployment.pod(installed[key])["containers"][0]["image"] = f"{ECR}/openg2p/farmer-registry/{image}:abcdef012345@{digest}"
    for doc in after:
        for container in deployment.pod(doc).get("containers", []):
            if "/eoan/farmer-registry/" in container["image"]:
                container["image"] = container["image"].replace(":" + TAG, ":" + TAG + "@" + digest)
    deployment.validate(before, after, ECR, TAG, images=images)
    dashboard = installed[("Deployment", "farmer-registry-dashboard-api")]
    deployment.pod(dashboard)["containers"][0]["image"] = "independent/dashboard:other"
    with pytest.raises(ValueError, match="Dashboard image must be retained"):
        deployment.validate(before, after, ECR, TAG, images=images)


@pytest.mark.parametrize("case", [
    "match", "wrong from", "wrong to", "unlisted container", "unlisted kind",
    "unlisted workload", "another environment", "empty list", "empty file", "missing file",
])
def test_expected_optional_image_change_is_exact(release, monkeypatch, tmp_path, case):
    _, after = release
    digest = "sha256:" + "b" * 64
    images = {c: {"tag": TAG, "digest": digest} for _, _, c in deployment.COMPONENTS.values()}
    for doc in after:
        for container in deployment.pod(doc).get("containers", []):
            if "/eoan/farmer-registry/" in container["image"]:
                container["image"] += "@" + digest
    before = copy.deepcopy(after)
    baseline = "example.org/id-generator:1.0.0"
    candidate = "openg2p/openg2p-id-generator:1.1.2"
    kind = "StatefulSet" if case == "unlisted kind" else "Deployment"
    suffix = "other" if case == "unlisted workload" else "id-generator"
    container_name = "sidecar" if case == "unlisted container" else "id-generator"
    for manifest, image in (
        (before, "example.org/id-generator:other" if case == "wrong from" else baseline),
        (after, "openg2p/openg2p-id-generator:1.1.3" if case == "wrong to" else candidate),
    ):
        resource = workload(kind, suffix, image)
        deployment.pod(resource)["containers"][0]["name"] = container_name
        manifest.append(resource)
    # The committed list is empty once a change has been applied, so each case brings its own entry.
    path = tmp_path / "expected-image-changes.json"
    monkeypatch.setattr(deployment, "EXPECTED_IMAGE_CHANGES", path)
    entry = {"environment": "dev", "kind": "Deployment", "name": "farmer-registry-id-generator",
             "container": "id-generator", "from": baseline, "to": candidate}
    if case != "missing file":
        path.write_text({"empty list": "[]", "empty file": ""}.get(case, json.dumps([entry])), encoding="utf-8")
    if case == "match":
        deployment.validate(before, after, ECR, TAG, images=images)
    else:
        environment = "staging" if case == "another environment" else "dev"
        with pytest.raises(ValueError, match="Optional component image changed"):
            deployment.validate(before, after, ECR, TAG, images=images, environment=environment)


CONNECTION = "REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE"


def with_setting(documents, suffix, name, value):
    for doc in documents:
        if doc["kind"] == "Deployment" and doc["metadata"]["name"] == "farmer-registry-" + suffix:
            deployment.pod(doc)["containers"][0]["env"].append({"name": name, "value": value})


def test_the_workers_connection_setting_may_change_to_the_charts_value(release):
    chart = deployment.load(ROOT / "helm/openg2p-farmer-registry/values.yaml")
    assert chart["registry"]["celeryWorker"]["envVars"][CONNECTION] == "0"
    before, after = release
    with_setting(before, "celery-worker", CONNECTION, "1800")
    with_setting(after, "celery-worker", CONNECTION, "0")
    deployment.validate(before, after, ECR, TAG)


@pytest.mark.parametrize("suffix,name,value", [
    ("celery-worker", CONNECTION, "60"),
    ("celery-worker", "REGISTRY_CELERY_WORKERS_DB_POOL_SIZE", "0"),
    ("staff-portal-api", CONNECTION, "0"),
])
def test_no_other_value_setting_or_workload_is_let_through(release, suffix, name, value):
    before, after = release
    with_setting(before, suffix, name, "1800")
    with_setting(after, suffix, name, value)
    with pytest.raises(ValueError, match="Existing environment/Secret reference changed: .*" + name):
        deployment.validate(before, after, ECR, TAG)


def test_a_staging_upgrade_does_not_carry_the_old_connection_setting_forward(release):
    before = release[0]
    with_setting(before, "celery-worker", CONNECTION, "1800")
    staged = deployment.prepare(
        {"global": {"registryHostname": deployment.configuration("staging")["registryHostname"]}}, before, ECR, TAG,
        environment="staging", images={c: {"tag": TAG, "digest": "sha256:" + "b" * 64} for _, _, c in deployment.COMPONENTS.values()})
    assert staged["registry"]["celeryWorker"]["envVars"][CONNECTION] == "0"
