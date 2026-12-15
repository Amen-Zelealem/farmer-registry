"""Dev Location reads use reviewed routes and service bindings."""
import copy

import pytest

from test_jenkins_deployment import ECR, TAG, deployment, release  # noqa: F401,F811  pytest fixture


def test_prepare_applies_reviewed_dev_routes_and_service_binding(release):  # noqa: F811
    reference = {"secretKeyRef": {"name": "existing-client", "key": "client_secret"}}
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"},
              "registry": {"staffApi": {"envVars": {
                  "REGISTRY_STAFF_PORTAL_API_MASTER_DATA_API_URL": "http://wrong-namespace",
                  "REGISTRY_STAFF_PORTAL_API_MASTER_DATA_CLIENT_ID": "existing-client"},
                  "envVarsFrom": {"REGISTRY_STAFF_PORTAL_API_MASTER_DATA_CLIENT_SECRET": reference,
                                  "REGISTRY_STAFF_PORTAL_API_DB_PASSWORD": {"secretKeyRef": {"name": "config-db", "key": "password"}}}}}}
    previous = copy.deepcopy(values)
    prepared = deployment.prepare(values, release[0], ECR, TAG)
    staff = prepared["registry"]["staffApi"]
    assert staff["envVars"]["REGISTRY_STAFF_PORTAL_API_MASTER_DATA_API_URL"] == "http://commons-services-master-data-api.commons.svc.cluster.local"
    assert staff["envVars"]["REGISTRY_STAFF_PORTAL_API_MASTER_DATA_TOKEN_URL"].startswith("https://keycloak.development.oanstaging.com/")
    assert staff["envVars"]["REGISTRY_STAFF_PORTAL_API_MASTER_DATA_CLIENT_ID"] == "farmer-registry-staff-portal"
    assert staff["envVarsFrom"]["REGISTRY_STAFF_PORTAL_API_MASTER_DATA_CLIENT_SECRET"] == {
        "secretKeyRef": {"name": "farmer-registry-staff-portal", "key": "client_secret", "optional": False}}
    # The manifest is a validation baseline and cannot replace configured Secret references.
    assert staff['envVarsFrom']['REGISTRY_STAFF_PORTAL_API_DB_PASSWORD'] == {
        'secretKeyRef': {'name': 'config-db', 'key': 'password'}}
    assert values == previous
    assert "keycloakBaseUrl" not in prepared["global"]
    assert deployment.location_overlay("staging-legacy") == {}
    staged = deployment.location_overlay("staging")
    assert staged["global"]["masterDataTokenUrl"] == "https://keycloak.qa.oanstaging.com/realms/staff/protocol/openid-connect/token"
    assert "development" not in str(staged)


def test_guard_allows_only_reviewed_dev_route_changes(release):  # noqa: F811
    before, after = release
    entry = {"name": "REGISTRY_STAFF_PORTAL_API_MASTER_DATA_API_URL", "value": "http://old"}
    deployment.pod(before[0])["containers"][0]["env"].append(entry)
    deployment.validate(before, after, ECR, TAG)
    changed = deployment.pod(after[0])["containers"][0]["env"]
    next(e for e in changed if e["name"] == entry["name"])["value"] = "http://unreviewed"
    with pytest.raises(ValueError, match="environment/Secret reference changed"):
        deployment.validate(before, after, ECR, TAG)


def test_missing_ui_route_is_rejected(release):  # noqa: F811
    before, after = release
    ui = next(d for d in after if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-staff-portal-ui"))
    deployment.pod(ui)["containers"][0]["env"] = []
    with pytest.raises(ValueError, match="Master Data routing was not rendered"):
        deployment.validate(before, after, ECR, TAG)


@pytest.mark.parametrize("failure", ["missing", "wrong"])
def test_dev_promotion_requires_approved_service_binding(release, failure):  # noqa: F811
    before, after = release
    env = deployment.pod(after[0])["containers"][0]["env"]
    name = "REGISTRY_STAFF_PORTAL_API_MASTER_DATA_CLIENT_SECRET"
    if failure == "missing":
        env[:] = [entry for entry in env if entry["name"] != name]
    else:
        next(entry for entry in env if entry["name"] == name)["valueFrom"]["secretKeyRef"]["optional"] = True
    with pytest.raises(ValueError, match="Master Data credentials were not rendered"):
        deployment.validate(before, after, ECR, TAG)


def test_dev_staff_ui_allows_the_location_map_hosts():
    env = deployment.location_env("staff-portal-ui")
    assert "https://tile.openstreetmap.org" in env["CSP_SRC_IMG"].split()
    assert "https://garage.development.oanstaging.com" in env["CSP_SRC_IMG"].split()
    assert "https://minio-farmer.development.oanstaging.com" in env["CSP_SRC_IMG"].split()
    assert "https://api.open-meteo.com" in env["CSP_SRC_CONNECT"].split()


def test_dev_object_store_host_is_garage_and_csp_allows_it(release):  # noqa: F811
    host = "garage.development.oanstaging.com"
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com",
                         "minioHost": "minio-farmer.development.oanstaging.com"}}
    prepared = deployment.prepare(values, release[0], ECR, TAG)
    assert prepared["global"]["minioHost"] == host
    assert "https://" + host in deployment.location_env("staff-portal-ui")["CSP_SRC_IMG"].split()
    assert deployment.object_store_env("staff-portal-api") == {"REGISTRY_STAFF_PORTAL_API_MINIO_ENDPOINT": host}
    assert deployment.object_store_env("staff-portal-ui") == {}
    assert deployment.object_store_overlay("staging-legacy") == {}


def test_saved_per_workload_endpoint_is_replaced_by_the_garage_host(release):  # noqa: F811
    host = "garage.development.oanstaging.com"
    values = {"global": {"registryHostname": "farmer-registry.development.oanstaging.com"},
              "registry": {"staffApi": {"envVars": {"REGISTRY_STAFF_PORTAL_API_MINIO_ENDPOINT": "minio-farmer.development.oanstaging.com"}},
                           "celeryWorker": {"envVarsFrom": {"REGISTRY_CELERY_WORKERS_MINIO_ENDPOINT": None}}}}
    prepared = deployment.prepare(values, release[0], ECR, TAG)
    assert prepared["registry"]["staffApi"]["envVars"]["REGISTRY_STAFF_PORTAL_API_MINIO_ENDPOINT"] == host
    assert prepared["registry"]["partnerApi"]["envVars"]["REGISTRY_PARTNER_API_MINIO_ENDPOINT"] == host
    assert prepared["registry"]["celeryWorker"]["envVars"]["REGISTRY_CELERY_WORKERS_MINIO_ENDPOINT"] == host
    assert "REGISTRY_CELERY_WORKERS_MINIO_ENDPOINT" not in prepared["registry"]["celeryWorker"]["envVarsFrom"]


def test_guard_allows_only_the_reviewed_object_store_host(release):  # noqa: F811
    before, after = release
    name = "REGISTRY_STAFF_PORTAL_API_MINIO_ENDPOINT"
    staff_before = next(d for d in before if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-staff-portal-api"))
    staff_after = next(d for d in after if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-staff-portal-api"))
    deployment.pod(staff_before)["containers"][0]["env"].append({"name": name, "value": "minio-farmer.development.oanstaging.com"})
    env = deployment.pod(staff_after)["containers"][0]["env"]
    env[:] = [e for e in env if e["name"] != name] + [{"name": name, "value": "garage.development.oanstaging.com"}]
    deployment.validate(before, after, ECR, TAG)
    env[-1]["value"] = "unreviewed.example.org"
    with pytest.raises(ValueError):
        deployment.validate(before, after, ECR, TAG)
