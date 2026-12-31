#!/usr/bin/env python3
"""Prepare and guard an existing dev release; never print private values."""
import copy
import json
import os
from pathlib import Path
import re
import sys
import uuid

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from environments import OAN_ENVIRONMENTS, configuration, namespace
import image_names

RELEASE = "farmer-registry"
EXPECTED_IMAGE_CHANGES = Path(__file__).with_name("expected-image-changes.json")
# Exact verified Registry UI hostnames of the dev release. Keep installed
# names valid during hostname migrations without rewriting the release's routes.
DEV_HOSTNAMES = {
    "registry.farmer-dev.oanstaging.com",
    "farmer-registry.development.oanstaging.com",
    "farmer-registry.development.oanstaging.com",
}
# The staging Registry UI hostname is the one in helm/environments/staging/delivery.yaml;
# staging has no historical aliases to carry.
COMPONENTS = {
    "staffApi": ("Deployment", "staff-portal-api", "staff-api"),
    "staffUi": ("Deployment", "staff-portal-ui", "staff-ui"),
    "partnerApi": ("Deployment", "partner-api", "partner-api"),
    "celeryWorker": ("Deployment", "celery-worker", "celery"),
    "celeryBeat": ("Deployment", "celery-beat-producer", "celery"),
    "dbSeed": ("Job", "db-seed", "db-seed"),
    "sanity": ("Job", "sanity", "sanity-tests"),
}


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def documents(path):
    return [d for d in yaml.safe_load_all(Path(path).read_text(encoding="utf-8")) if isinstance(d, dict)]


def schema_probe(api, image):
    """Read the DB with existing Secret references while API replicas are stopped."""
    if api.get('metadata', {}).get('name') != RELEASE + '-staff-portal-api' or api['metadata'].get('namespace') != 'far':
        raise ValueError('Schema probe requires the staging staff API Deployment')
    if not image_names.is_pinned_image(image, 'staff-api'):
        raise ValueError('Schema probe requires the tested immutable staging API image')
    source = pod(api)
    containers = [c for c in source['containers'] if c['name'] == 'staff-portal-api']
    if len(containers) != 1 or containers[0].get('envFrom'):
        raise ValueError('Explicit staff API DB environment required')
    env = [copy.deepcopy(e) for e in containers[0].get('env', []) if e['name'].startswith('REGISTRY_STAFF_PORTAL_API_DB_')]
    names = [e['name'] for e in env]
    if len(set(names)) != len(names) or any('REGISTRY_STAFF_PORTAL_API_DB_' + key not in names for key in ('HOSTNAME', 'DBNAME', 'USERNAME', 'PASSWORD')):
        raise ValueError('Incomplete or duplicate schema probe DB configuration')
    database = next(e for e in env if e['name'].endswith('_DB_DBNAME'))
    if database.get('value') != configuration('staging-legacy')['registryDatabase']:
        raise ValueError('Schema probe cannot target another database')
    probe = {'restartPolicy': 'Never', 'automountServiceAccountToken': False,
             'containers': [{'name': 'schema', 'image': image, 'env': env,
                             'command': ['python3', '-c', (Path(__file__).resolve().parents[2] / 'scripts/operations/commons/check_geo_schema.py').read_text(encoding='utf-8')],
                             'resources': {'requests': {'cpu': '50m', 'memory': '64Mi'}, 'limits': {'memory': '256Mi'}}}]}
    for key in ('imagePullSecrets', 'serviceAccountName', 'securityContext', 'nodeSelector', 'tolerations'):
        if key in source:
            probe[key] = copy.deepcopy(source[key])
    if 'securityContext' in containers[0]:
        probe['containers'][0]['securityContext'] = copy.deepcopy(containers[0]['securityContext'])
    return {'apiVersion': 'batch/v1', 'kind': 'Job',
            'metadata': {'name': 'farmer-schema-' + uuid.uuid4().hex[:12], 'namespace': 'far'},
            'spec': {'backoffLimit': 0, 'activeDeadlineSeconds': 90, 'ttlSecondsAfterFinished': 300,
                     'template': {'metadata': {'annotations': {'sidecar.istio.io/inject': 'false'}}, 'spec': probe}}}


def index(docs, environment="dev"):
    result = {}
    for d in docs:
        key = (d["kind"], d["metadata"]["name"])
        if key in result:
            raise ValueError(f"Duplicate resource: {key}")
        if d["metadata"].get("namespace", namespace(environment)) != namespace(environment):
            raise ValueError(f"Resource outside selected environment: {key}")
        result[key] = d
    return result


def pod(d):
    spec = d.get("spec", {})
    if d.get("kind") == "CronJob":
        spec = spec.get("jobTemplate", {}).get("spec", {})
    return spec.get("template", {}).get("spec", {})


def envs(d, include_init=True):
    result = {}
    for container in pod(d).get("containers", []) + (pod(d).get("initContainers", []) if include_init else []):
        entries = container.get("env", [])
        variables = {e["name"]: e for e in entries}
        if container["name"] in result or len(variables) != len(entries):
            raise ValueError("Duplicate workload container/environment entry")
        result[container["name"]] = variables
    return result


def reconcile_dev(values, before, chart_pin=None):
    """Carry installed literals and references through the chart's public values."""
    old = index(before)
    packaged = {}
    if os.environ.get('OAN_CHART_ARCHIVE'):
        from oan_chart import defaults
        packaged = defaults(os.environ['OAN_CHART_ARCHIVE'], chart_pin)
    for component, (kind, suffix, _) in COMPONENTS.items():
        if kind != 'Deployment':
            continue
        previous = old.get((kind, RELEASE + '-' + suffix))
        if previous is None:
            continue
        target = values['registry'].setdefault(component, {})
        installed = {}
        for variables in envs(previous).values():
            for name, entry in variables.items():
                if name in installed and installed[name] != entry:
                    raise ValueError('Installed init/application environments cannot share chart values')
                installed[name] = entry
        for field in ('envVars', 'envVarsFrom'):
            for name in packaged.get('registry', {}).get(component, {}).get(field, {}):
                if name not in installed:
                    target.setdefault(field, {})[name] = None
                    other = 'envVarsFrom' if field == 'envVars' else 'envVars'
                    target.setdefault(other, {})[name] = None
        for name, entry in installed.items():
            field, other = ('envVarsFrom', 'envVars') if 'valueFrom' in entry else ('envVars', 'envVarsFrom')
            value = entry.get('valueFrom', entry.get('value', ''))
            if '{{' in json.dumps(value):
                raise ValueError('Installed environment contains template syntax; explicit reconciliation required')
            target.setdefault(field, {})[name] = copy.deepcopy(value)
            # Null removes a packaged default from the other Helm map.
            target.setdefault(other, {})[name] = None
    retain_dashboard(values, old, retain_settings=True)
    return values


def retain_dashboard(values, old, *, retain_settings=False):
    dashboard = old.get(('Deployment', RELEASE + '-dashboard-api'))
    if dashboard:
        containers = pod(dashboard)['containers']
        if len(containers) != 1:
            raise ValueError('Dashboard container layout cannot be represented')
        image = containers[0]['image']
        repository, sep, digest = image.partition('@')
        target = values.setdefault('dashboardApi', {})
        target['enabled'] = True
        if sep:
            target['image'] = {'repository': repository, 'digest': digest}
        else:
            repository, sep, tag = image.rpartition(':')
            if not sep:
                raise ValueError('Installed dashboard requires an explicit image tag')
            target['image'] = {'repository': repository, 'tag': tag, 'digest': None}
        if not retain_settings:
            return
        variables = envs(dashboard)[containers[0]['name']]
        for name, field in [('GEO_LEVEL_TOTALS', 'geoLevelTotals'), ('ALLOWED_ORIGINS', 'allowedOrigins')]:
            if name in variables:
                target[field] = json.loads(variables[name]['value'])
        for name, field in [('DB_POOL_MIN_SIZE', 'minSize'), ('DB_POOL_MAX_SIZE', 'maxSize')]:
            if name in variables:
                target.setdefault('dbPool', {})[field] = int(variables[name]['value'])


IMAGE_REFERENCE = re.compile(r"(?P<registry>\d{12}\.dkr\.ecr\.ap-south-1\.amazonaws\.com)/(?P<repository>[^:@\s]+)"
                             r"(?::(?P<tag>[A-Za-z0-9_.-]+))?(?:@(?P<digest>sha256:[0-9a-f]{64}))?")


def image_root(registry, tag):
    """The registry host of a build. Its tag is image_names.py's, or the commit12 tag a staging record still carries."""
    if not re.fullmatch(r"\d{12}\.dkr\.ecr\.ap-south-1\.amazonaws\.com", registry):
        raise ValueError("Expected an ap-south-1 ECR registry")
    if not (image_names.is_tag(tag) or re.fullmatch(r"[0-9a-f]{12}", tag)):
        raise ValueError("Expected a <version>-<branch>.<build> image tag")
    return registry


def image_repository(root, component, images=None):
    """The repository the release must run for `component`: the recorded one (a staging record) or this build's."""
    recorded = (images or {}).get(component, {}).get("repository")
    return recorded or root + "/" + image_names.repository(component)


def built_image(component, image):
    """True when `image` is a Registry image of `component` in ECR, under its eoan name or its name before eoan."""
    match = IMAGE_REFERENCE.fullmatch(image or "")
    return bool(match) and image_names.is_repository(match["repository"], component)


def environment_overlay(name, environment="dev"):
    """helm/environments/<environment>/<name>.yaml; empty for environments that do not deploy the OAN chart."""
    if environment not in OAN_ENVIRONMENTS:
        return {}
    return load(Path(__file__).resolve().parents[2] / "helm/environments" / environment / (name + ".yaml"))


def partner_api_search_env():
    """The partner API's DCI search settings, as the chart's own values.yaml sets them.

    Staging reconciliation nulls every packaged default the installed workload does not have yet, to keep the
    installed workload as it is; a null does not remove a default the parent chart sets, it leaves an
    empty variable, and the new partner API pod then cannot start (an empty JSON setting). These are
    settings OAN adds on purpose, so they are pinned explicitly like the other approved variables."""
    values = load(Path(__file__).resolve().parents[2] / "helm/openg2p-farmer-registry/values.yaml")
    env = values.get("registry", {}).get("partnerApi", {}).get("envVars", {})
    return {name: value for name, value in env.items() if name.startswith("REGISTRY_PARTNER_API_DCI_")}


def reference_env(suffix):
    """The application reference format, as the chart's own values.yaml sets it.

    The platform image's default ends in one random digit, so records created in the same second
    collide. Pinned here for the reason partner_api_search_env gives: staging reconciliation would null it."""
    component = {"staff-portal-api": "staffApi", "partner-api": "partnerApi", "celery-worker": "celeryWorker"}.get(suffix)
    if component is None:
        return {}
    values = load(Path(__file__).resolve().parents[2] / "helm/openg2p-farmer-registry/values.yaml")
    name = "REGISTRY_CORE_APPLICATION_REFERENCE_FORMAT"
    return {name: values["registry"][component]["envVars"][name]}


def worker_connection_env(suffix):
    """The one approved value of the Celery worker's connection setting; the chart's values.yaml says why it is 0.

    The platform chart sets 1800, so the installed worker has that value and the upgrade changes it."""
    return {"REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE": "0"} if suffix == "celery-worker" else {}


def identity_overlay(environment="dev"):
    return load(Path(__file__).resolve().parents[2] / "helm/environments" / environment / "farmer-identity.yaml")


def identity_env(suffix, environment="dev"):
    component = {"staff-portal-ui": "staffUi", "staff-portal-api": "staffApi",
                 "partner-api": "partnerApi", "celery-worker": "celeryWorker"}.get(suffix)
    values = identity_overlay(environment)["registry"].get(component, {})
    return {**values.get("envVarsFrom", {}), **values.get("envVars", {})}


def env_entry(name, value):
    """Render the chart's literal-or-valueFrom env contract for validation."""
    return {"name": name, "valueFrom" if isinstance(value, dict) else "value": value}


def master_data_env(suffix, environment="dev"):
    return {name: value for name, value in identity_env(suffix, environment).items()
            if name.endswith(("_MASTER_DATA_CLIENT_ID", "_MASTER_DATA_CLIENT_SECRET"))}


def location_overlay(environment="dev"):
    return environment_overlay("farmer-location", environment)


def location_env(suffix, environment="dev"):
    component = {"staff-portal-ui": "staffUi", "staff-portal-api": "staffApi",
                 "partner-api": "partnerApi", "celery-worker": "celeryWorker"}.get(suffix)
    return location_overlay(environment).get("registry", {}).get(component, {}).get("envVars", {})


def outgestion_overlay(environment="dev"):
    return environment_overlay("farmer-outgestion", environment)


def outgestion_env(suffix, environment="dev"):
    component = {"staff-portal-api":"staffApi", "partner-api":"partnerApi", "celery-worker":"celeryWorker"}.get(suffix)
    return outgestion_overlay(environment).get("registry", {}).get(component, {}).get("envVars", {})


def object_store_overlay(environment="dev"):
    """The Commons object store's public host (global.minioHost); only environments that set it have the file."""
    if environment not in OAN_ENVIRONMENTS:
        return {}
    path = Path(__file__).resolve().parents[2] / "helm/environments" / environment / "farmer-object-store.yaml"
    return load(path) if path.exists() else {}


# The chart renders global.minioHost into these variables, one per workload.
OBJECT_STORE_ENV = {"staff-portal-api": "REGISTRY_STAFF_PORTAL_API_MINIO_ENDPOINT",
                    "partner-api": "REGISTRY_PARTNER_API_MINIO_ENDPOINT",
                    "celery-worker": "REGISTRY_CELERY_WORKERS_MINIO_ENDPOINT"}


def object_store_env(suffix, environment="dev"):
    host = object_store_overlay(environment).get("global", {}).get("minioHost")
    return {OBJECT_STORE_ENV[suffix]: host} if host and suffix in OBJECT_STORE_ENV else {}


def registrant_auth_overlay(environment="dev"):
    """Fayda (eSignet) verification for the farmer register; hostnames only differ per environment."""
    return environment_overlay("farmer-registrant-auth", environment)


def dci_signing_overlay(environment="dev"):
    """The partner API's DCI response-signing key (chart dciSigning hook)."""
    return environment_overlay("farmer-dci-signing", environment)


# Reviewed new persistent resources: the release's own ECR pull-secret refresher
# (helm/openg2p-farmer-registry/templates/ecr-pull-secret.yaml, farmer-pull-secret.yaml overlay).
ECR_REFRESHER = {(kind, RELEASE + "-ecr-refresh") for kind in ("ServiceAccount", "Role", "RoleBinding", "CronJob")}


def pull_secret_overlay(environment="dev"):
    """The release's own ECR pull secret and its refresher."""
    return environment_overlay("farmer-pull-secret", environment)


def merge(target, overlay):
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def prepare(values, before, registry, tag, migrate_identity=False, environment="dev", images=None, chart_pin=None, fresh=False):
    root = image_root(registry, tag)
    old = index(before, environment)
    # An upgrade needs a baseline for preservation checks.
    if fresh:
        if before:
            raise ValueError("A fresh install starts from no installed resources")
    elif ("Deployment", RELEASE + "-staff-portal-api") not in old:
        raise ValueError("Existing Registry deployment required")
    values = copy.deepcopy(values)
    if not isinstance(values, dict) or not values.get("global", {}).get("registryHostname"):
        raise ValueError("Existing environment values required; refusing default-host installation")
    allowed = DEV_HOSTNAMES if environment == "dev" else {configuration(environment)["registryHostname"]}
    if values["global"]["registryHostname"] not in allowed:
        raise ValueError("This pipeline targets only the verified dev Registry hostname" if environment == "dev"
                         else "Registry hostname does not match staging")
    config = values.setdefault("registry", {})
    if environment == "dev":
        # The optional in-release dashboard has its own image lifecycle.
        retain_dashboard(values, old)
    elif environment == "staging" and not fresh:
        reconcile_dev(values, before, chart_pin)
        # Preserve the existing staging routes until that environment is migrated.
        for suffix, path in {
            "staff-portal-ui": ("staffUi",),
            "staff-portal-api": ("staffApi",),
            "partner-api": ("partnerApi",),
            "id-generator": ("idgenerator", "idGenerator"),
        }.items():
            route = old.get(("VirtualService", RELEASE + "-" + suffix))
            if route is None:
                continue
            gateways = route.get("spec", {}).get("gateways", [])
            if not isinstance(gateways, list) or len(gateways) != 1 or not isinstance(gateways[0], str) or not gateways[0].strip():
                raise ValueError(f"Installed gateway cannot be represented by the pinned chart: {suffix}")
            target = config
            for part in path:
                target = target.setdefault(part, {})
            target.setdefault("istio", {}).setdefault("virtualservice", {})["gateway"] = gateways[0]
    for component, (_, _, image) in COMPONENTS.items():
        pinned_tag = images[image]["tag"] + "@" + images[image]["digest"] if images else tag
        config.setdefault(component, {}).setdefault("image", {}).update(repository=image_repository(root, image, images),
                                                                      tag=pinned_tag)
        if images:
            # Bitnami image helpers prefer digest to tag; overwrite saved pins.
            config[component]['image']['digest'] = ''
    if environment in OAN_ENVIRONMENTS and images:
        values.setdefault('analytics', {})['image'] = {
            'repository': image_repository(root, 'db-seed', images),
            'tag': images['db-seed']['tag'] + '@' + images['db-seed']['digest']}
    # Some installed workers use additional AWE credentials. Keep their Secret
    # references, and let the chart and environment own the ordinary AWE settings.
    worker = old.get(("Deployment", RELEASE + "-celery-worker"), {})
    for container in envs(worker).values():
        for name, item in container.items():
            if not name.startswith("REGISTRY_CELERY_WORKERS_AWE_"):
                continue
            reference = item.get("valueFrom", {})
            if environment == "dev" and "secretKeyRef" not in reference:
                continue
            target = "envVarsFrom" if reference else "envVars"
            other = "envVars" if reference else "envVarsFrom"
            if environment == "staging" or name not in config["celeryWorker"].get(other, {}):
                config["celeryWorker"].setdefault(target, {}).setdefault(name, reference or item.get("value"))
    # Sample farmers on New Dev only, as Crop and Livestock load theirs there (their samples reference these farmers);
    # staging loads them only with its LOAD_SAMPLE_DATA build option. The loader skips farmers already present and
    # never fails the upgrade.
    config["dbSeed"].update(loadGeoData=False, loadSampleData=environment == "dev", loadImages=False, loadTemplates=True)
    config["dbSeed"].setdefault("intakeSeed", {})["enabled"] = False
    # Deployment smoke only; the e2e fixture suite creates users and synthetic
    # records. Do not run those mutations on dev as a side effect of merging.
    config["sanity"].update(enabled=True, runE2e=False, failOnError=True)
    values.setdefault("analytics", {}).setdefault("bulkSample", {})["enabled"] = False
    # rc.544 lacks the adopted layout's automatic reporting generator.
    # Maintained SQL reports and their refresh job remain enabled.
    values["analytics"].setdefault("reportingViews", {})["generate"] = False
    # Do not turn on new publishing/import jobs in shared Superset by default.
    values["analytics"].setdefault("dashboards", {}).setdefault("enabled", False)
    values.setdefault("mapsContent", {}).setdefault("enabled", False)
    # This narrow credential repair also applies on normal dev promotions.
    for component, (_, suffix, _) in COMPONENTS.items():
        approved = master_data_env(suffix, environment)
        for name, value in approved.items():
            target, other = ("envVarsFrom", "envVars") if isinstance(value, dict) else ("envVars", "envVarsFrom")
            config[component].setdefault(target, {})[name] = copy.deepcopy(value)
            config[component].get(other, {}).pop(name, None)
    if migrate_identity:
        merge(values, identity_overlay(environment))
    # Repair stale Master Data endpoints alongside the approved service binding.
    # Qualify the Commons service explicitly across namespace boundaries.
    merge(values, location_overlay(environment))
    merge(values, outgestion_overlay(environment))
    merge(values, object_store_overlay(environment))
    # An explicit workload endpoint takes precedence over global.minioHost.
    for component, (_, suffix, _) in COMPONENTS.items():
        for name, value in object_store_env(suffix, environment).items():
            config[component].setdefault("envVars", {})[name] = value
            config[component].get("envVarsFrom", {}).pop(name, None)
    if environment == "staging":
        for name, value in partner_api_search_env().items():
            config["partnerApi"].setdefault("envVars", {})[name] = value
            config["partnerApi"].get("envVarsFrom", {}).pop(name, None)
    if environment == "staging":
        for component, (_, suffix, _) in COMPONENTS.items():
            for name, value in {**reference_env(suffix), **worker_connection_env(suffix)}.items():
                config[component].setdefault("envVars", {})[name] = value
                config[component].get("envVarsFrom", {}).pop(name, None)
    merge(values, registrant_auth_overlay(environment))
    merge(values, dci_signing_overlay(environment))
    merge(values, pull_secret_overlay(environment))
    if environment == "staging":
        if not images:
            raise ValueError("Staging requires a tested image set pinned by digest")
        merge(values, identity_overlay("staging"))
    return values


NOTIFICATION_ENV = {
    "staffUi": ("NOTIFICATION_BACKEND_URL", "NOTIFICATION_WEBSOCKET_URL"),
    **dict.fromkeys(("staffApi", "partnerApi", "celeryWorker", "celeryBeat"),
                    ("NOTIFICATION_ENABLED", "NOTIFICATION_PROVIDER_URL")),
}


def validate_notifications(new, values):
    for component, names in NOTIFICATION_ENV.items():
        kind, suffix, _ = COMPONENTS[component]
        [variables] = envs(new[(kind, RELEASE + "-" + suffix)], include_init=False).values()
        configured = values["registry"][component]["envVars"]
        for name in names:
            if variables.get(name) != env_entry(name, configured[name]):
                raise ValueError(f"New Dev notification setting did not render: {suffix}/{name}")


def configurable_dev_env(key, container, name, previous, current, settings, workload):
    if key[0] != "Deployment" or container not in {c["name"] for c in pod(workload)["containers"]}:
        return False
    component = next((component for component, (kind, suffix, _) in COMPONENTS.items()
                      if key == (kind, RELEASE + "-" + suffix)), None)
    if component is None:
        return False
    if name in NOTIFICATION_ENV.get(component, ()):
        return True  # checked against the prepared configuration below
    if "valueFrom" in previous or (current is not None and "valueFrom" in current):
        return False
    if re.search(r"(?:^|_)(?:DB|DBNAME|DATABASE|PASSWORD|SECRET|CREDENTIAL|TOKEN|KEY)(?:_|$)", name):
        return False
    if name.startswith("REGISTRY_CELERY_WORKERS_AWE_"):
        return name in settings["registry"].get(component, {}).get("envVars", {}) and bool(current and current.get("value"))
    return True


def validate(before, after, registry, tag, migrate_identity=False, environment="dev", images=None, fresh=False, values=None):
    root = image_root(registry, tag)
    old, new = index(before, environment), index(after, environment)
    expected_changes = []
    if environment in OAN_ENVIRONMENTS and images:
        try:
            expected_changes = json.loads(EXPECTED_IMAGE_CHANGES.read_text(encoding="utf-8").strip() or "[]")
        except FileNotFoundError:
            pass
    for key, previous in old.items():
        # Hook/revision Jobs are short-lived. Persistent release resources must
        # all remain, including dashboard, PVCs, Services and ingress routes.
        if key[0] == "Job" or previous.get("metadata", {}).get("annotations", {}).get("helm.sh/hook"):
            continue
        if key not in new:
            raise ValueError(f"Upgrade would remove {key}; explicit ownership migration required")
        current = new[key]
        if previous.get('metadata', {}).get('labels', {}).get('app.kubernetes.io/managed-by') != current.get('metadata', {}).get('labels', {}).get('app.kubernetes.io/managed-by'):
            raise ValueError(f'Existing Helm manager changed: {key}')
        for field in ('ownerReferences',):
            if previous.get('metadata', {}).get(field) != current.get('metadata', {}).get(field):
                raise ValueError(f'Existing ownership changed: {key}')
        for field in ('meta.helm.sh/release-name', 'meta.helm.sh/release-namespace'):
            if previous.get('metadata', {}).get('annotations', {}).get(field) != current.get('metadata', {}).get('annotations', {}).get(field):
                raise ValueError(f'Existing Helm ownership changed: {key}')
        if key[0] in ("Deployment", "StatefulSet"):
            if previous["spec"].get("selector") != current["spec"].get("selector"):
                raise ValueError(f"Immutable selector changed: {key}")
            old_env, new_env = envs(previous), envs(current)
            for group in ('containers', 'initContainers'):
                old_containers = {c['name']: c for c in pod(previous).get(group, [])}
                new_containers = {c['name']: c for c in pod(current).get(group, [])}
                if old_containers.keys() != new_containers.keys():
                    raise ValueError(f'Existing container layout changed: {key}/{group}')
                for name, container in old_containers.items():
                    if container.get('envFrom') != new_containers[name].get('envFrom'):
                        raise ValueError(f'Existing environment/Secret sources changed: {key}/{name}')
                    if group == 'initContainers' and container.get('image') != new_containers[name].get('image'):
                        raise ValueError(f'Existing init image changed: {key}/{name}')
            for container, variables in old_env.items():
                for name, value in variables.items():
                    candidate = new_env.get(container, {}).get(name)
                    if candidate != value:
                        if environment == "dev" and values is not None and configurable_dev_env(
                                key, container, name, value, candidate, values, current):
                            continue
                        suffix = key[1].removeprefix(RELEASE + "-")
                        approved = dict(identity_env(suffix, environment) if migrate_identity or environment == "staging" else master_data_env(suffix, environment))
                        approved.update(location_env(suffix, environment))
                        approved.update(outgestion_env(suffix, environment))
                        approved.update(object_store_env(suffix, environment))
                        approved.update(reference_env(suffix))
                        approved.update(worker_connection_env(suffix))
                        if name not in approved or new_env.get(container, {}).get(name) != env_entry(name, approved[name]):
                            raise ValueError(f"Existing environment/Secret reference changed: {key[1]}/{container}/{name}")
            if pod(previous).get("imagePullSecrets", []) != pod(current).get("imagePullSecrets", []):
                raise ValueError(f"Image-pull credentials changed: {key}")
        if key[0] == "VirtualService" and previous["spec"] != current["spec"]:
            raise ValueError(f"Existing ingress route changed: {key}")
        if key[0] == "Service":
            for field in ("type", "ports", "selector", "externalName"):
                if previous["spec"].get(field) != current["spec"].get(field):
                    raise ValueError(f"Existing service routing changed: {key}/{field}")
        if key[0] == "PersistentVolumeClaim" and previous["spec"] != current["spec"]:
            raise ValueError(f"Persistent volume claim changed: {key}")
        if key[0] == "Secret" and any(previous.get(field) != current.get(field) for field in ("data", "stringData", "type")):
            raise ValueError(f"Existing Secret contents changed: {key}")
        if key == ("Deployment", RELEASE + "-dashboard-api"):
            if [c["image"] for c in pod(previous)["containers"]] != [c["image"] for c in pod(current)["containers"]]:
                raise ValueError("Dashboard image must be retained by this Registry deployment")
        if environment in OAN_ENVIRONMENTS and images:
            for group in ('containers', 'initContainers'):
                current_images = {c['name']: c.get('image') for c in pod(current).get(group, [])}
                for container in pod(previous).get(group, []):
                    previous_image = container.get('image', '')
                    # The installed release may still run the images of their names before eoan.
                    built = any(built_image(component, previous_image) for component in images)
                    candidate_image = current_images.get(container['name'])
                    if built or container.get('image') == candidate_image:
                        continue
                    if {
                        'environment': environment,
                        'kind': key[0],
                        'name': key[1],
                        'container': container['name'],
                        'from': container.get('image'),
                        'to': candidate_image,
                    } not in expected_changes:
                        raise ValueError(f'Optional component image changed: {key}/{container["name"]}')
    for _, (kind, suffix, component) in COMPONENTS.items():
        key = (kind, RELEASE + "-" + suffix)
        if key not in new or not pod(new[key]).get("containers"):
            raise ValueError(f"Missing required image workload: {key}")
        expected = image_repository(root, component, images) + ":" + (
            images[component]["tag"] + "@" + images[component]["digest"] if images else tag)
        if pod(new[key])["containers"][0]["image"] != expected:
            raise ValueError(f"Wrong commit image: {key}")
    if environment == "dev" and values is not None:
        validate_notifications(new, values)
    public = new.get(("Deployment", RELEASE + "-staff-portal-ui-public"))
    if public:
        expected = image_repository(root, "staff-ui", images) + ":" + (
            images["staff-ui"]["tag"] + "@" + images["staff-ui"]["digest"] if images else tag)
        if [c.get("image") for c in pod(public).get("containers", [])] != [expected]:
            raise ValueError("Public staff UI must use the accepted Registry staff UI image")
    if migrate_identity:
        for suffix in ("staff-portal-ui", "staff-portal-api", "partner-api", "celery-worker"):
            current = new[("Deployment", RELEASE + "-" + suffix)]
            environments = list(envs(current, include_init=False).values())
            if len(environments) != 1:
                raise ValueError("Identity migration requires one application container per workload")
            for name, value in identity_env(suffix, environment).items():
                if environments[0].get(name) != env_entry(name, value):
                    raise ValueError(f"Identity migration was not rendered: {suffix}/{name}")
    if environment in OAN_ENVIRONMENTS:
        for suffix in ("staff-portal-ui", "staff-portal-api", "partner-api", "celery-worker"):
            current = new.get(("Deployment", RELEASE + "-" + suffix), {})
            environments = list(envs(current, include_init=False).values())
            if len(environments) != 1:
                raise ValueError("Master Data routing requires one application container per workload")
            for name, value in {**location_env(suffix, environment), **outgestion_env(suffix, environment),
                                **object_store_env(suffix, environment)}.items():
                if environments[0].get(name) != {"name": name, "value": value}:
                    raise ValueError(f"Master Data routing was not rendered: {suffix}/{name}")
            for name, value in master_data_env(suffix, environment).items():
                if environments[0].get(name) != env_entry(name, value):
                    raise ValueError(f"Master Data credentials were not rendered: {suffix}/{name}")
    if environment == "staging":
        if not images:
            raise ValueError("Staging requires immutable image digests")
        partner = next(iter(envs(new[("Deployment", RELEASE + "-partner-api")]).values()))
        if partner.get("REGISTRY_PARTNER_API_SIGNATURE_VALIDATION_ENABLED") != {"name": "REGISTRY_PARTNER_API_SIGNATURE_VALIDATION_ENABLED", "value": "true"}:
            raise ValueError("Partner signature verification must stay enabled")
        for suffix in ("staff-portal-api", "partner-api", "celery-worker"):
            current = next(iter(envs(new[("Deployment", RELEASE + "-" + suffix)]).values()))
            for name, value in identity_env(suffix, "staging").items():
                if current.get(name) != env_entry(name, value):
                    raise ValueError(f"Staging staff identity was not rendered: {suffix}/{name}")
    for key, d in new.items():
        # Hook resources (a Job and the ServiceAccount, Role, ConfigMap it
        # runs with) are recreated on every install/upgrade; only a new
        # resource that would persist needs a reviewed baseline.
        is_hook = key[0] == 'Job' or bool(d.get('metadata', {}).get('annotations', {}).get('helm.sh/hook'))
        if environment in OAN_ENVIRONMENTS and not fresh and key not in old and not is_hook and key not in ECR_REFRESHER:
            raise ValueError(f'Unexpected persistent resource: {key}')
        if key[1].startswith(("commons-", "farmer-connector")):
            raise ValueError(f"Registry must not own shared/connector resource: {key}")
        if key[0] in ("ClusterRole", "ClusterRoleBinding", "Namespace", "PersistentVolume",
                      "CustomResourceDefinition", "StorageClass", "APIService",
                      "MutatingWebhookConfiguration", "ValidatingWebhookConfiguration"):
            raise ValueError(f"Registry must remain namespace-scoped: {key}")
        for container in pod(d).get("containers", []):
            if environment in OAN_ENVIRONMENTS and images:
                for component in images:
                    prefix = image_repository(root, component, images)
                    image = container.get('image', '')
                    if image.startswith((prefix + ':', prefix + '@')) and image != prefix + ':' + images[component]['tag'] + '@' + images[component]['digest']:
                        raise ValueError(f'Built component did not use recorded digest: {key}')
            # The geography and image loaders never run from a deploy. The sample loader runs on New Dev
            # (prepare() turns it on there only); staging turns it on with its build option, outside this check.
            refused = ("LOAD_GEO_DATA", "LOAD_IMAGES") if environment == "dev" else ("LOAD_GEO_DATA", "LOAD_SAMPLE_DATA", "LOAD_IMAGES")
            for e in container.get("env", []):
                if e["name"] in refused and e.get("value") != "false":
                    raise ValueError(f"Demo/geography loader enabled: {key}/{e['name']}")


def release_status(status, require_deployed=False, environment="dev"):
    if status.get("name") != RELEASE or status.get("namespace") != namespace(environment):
        raise ValueError("Expected farmer-registry in the selected environment namespace")
    revision = status.get("version")
    if type(revision) is not int or revision < 1:
        raise ValueError("Expected a positive Helm release revision")
    state = status.get("info", {}).get("status")
    allowed = ("deployed",) if require_deployed else ("deployed", "failed")
    if state not in allowed:
        # Do not print arbitrary Helm descriptions, which may contain private data.
        known = state if state in ("pending-install", "pending-upgrade", "pending-rollback",
                                  "uninstalling", "uninstalled", "superseded", "failed") else "unknown"
        raise ValueError(f"Helm revision {revision} is {known}; resolve Helm state first")
    return state


def unchanged_release(before, current, environment="dev"):
    if (release_status(before, environment=environment), before["version"]) != (release_status(current, environment=environment), current["version"]):
        raise ValueError("Helm revision/state changed during preflight; rerun against the latest release")


def registry_provenance(registry, tag, commit):
    root = image_root(registry, tag)
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not image_names.is_tag(tag):
        raise ValueError("Invalid Registry source provenance")
    images = {}
    for line in Path("service-outcomes/registry-images.tsv").read_text(encoding="utf-8").splitlines():
        component, image, digest = line.split("\t")
        if component not in {c[2] for c in COMPONENTS.values()} or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError("Invalid Registry image provenance")
        if image != image_repository(root, component) + ":" + tag or component in images:
            raise ValueError("Invalid Registry image provenance")
        images[component] = {"image": image, "tag": tag, "digest": digest}
    if set(images) != {c[2] for c in COMPONENTS.values()}:
        raise ValueError("Missing Registry image provenance")
    return images


# A value after "=" or ":" under a key that names a secret, an Authorization
# header, credentials in a URL, and long token-like runs are replaced by ***.
# A template file name (templates/secret.yaml:4:3) is a place, not a key.
_SECRET_KEY = (r"(?<![\w.-])(?![\w.-]*\.(?:ya?ml|tpl|json|txt)\b)"
               r"[\w.-]*(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|private[_-]?key|credential|auth|cert|dsn"
               r"|connection[_-]?string)[\w.-]*")
_MASKS = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer|basic)?\s*\S+"), r"\1***"),
    (re.compile(rf"(?i)(\"?{_SECRET_KEY}\"?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;}}\]]+)"), r"\1***"),
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), r"\1***@"),
    (re.compile(r"[A-Za-z0-9+_=-]{32,}"), "***"),  # no "/": paths stay readable
)
_ERROR_LINE_LIMIT = 600


def masked(line):
    """One line of tool output with every secret-looking value replaced by ***."""
    for pattern, replacement in _MASKS:
        line = pattern.sub(replacement, line)
    return line


def helm_error_line(log):
    """Helm's first "Error:" line, masked and cut to 600 characters, or None."""
    for line in log.splitlines():
        line = line.strip()
        if line.startswith("Error:"):
            line = masked(line)
            return line if len(line) <= _ERROR_LINE_LIMIT else line[:_ERROR_LINE_LIMIT] + "…"
    return None


def upgrade_diagnostic(log):
    """Classify Helm errors, and add Helm's own first error line with secrets masked.

    The classes say what kind of failure it was; the error line says which
    resource, template or value, which a class alone cannot (a render failure
    used to be "unclassified"). Manifests and other output lines are never
    echoed."""
    patterns = [
        (r'BackoffLimitExceeded|backoff limit', 'A hook Job exhausted its retries.'),
        (r'ImagePullBackOff|ErrImagePull|pull access denied', 'A workload could not pull its image.'),
        (r'timed out|context deadline exceeded', 'Helm timed out waiting for resources or hooks.'),
        (r'another operation .*in progress', 'Another Helm operation is in progress.'),
        (r'forbidden|Unauthorized', 'Kubernetes authorization rejected the operation.'),
        (r'cannot patch|field is immutable', 'Kubernetes rejected a resource update.'),
        (r'failed (?:pre|post)-(?:install|upgrade)|hooks? failed', 'A Helm lifecycle hook failed.'),
        (r'no matches for kind|resource mapping not found', 'A required Kubernetes API or CRD is unavailable.'),
        (r'connection refused|no such host|TLS handshake timeout', 'The Kubernetes endpoint could not be reached.'),
        (r'execution error at|template: \S+:\d+|parse error|nil pointer evaluating', 'The chart failed to render.'),
        (r"values don't meet the specifications of the schema|values\.schema\.json", "The values do not match the chart's schema."),
        (r'error validating data|unable to build kubernetes objects|error converting YAML to JSON', 'A rendered manifest is not valid Kubernetes.'),
        (r'exists and cannot be imported into the current release|invalid ownership metadata', 'A resource is owned outside this release.'),
        (r'found in Chart\.yaml, but missing in charts/|dependenc(?:y|ies).*(?:missing|not found|out of sync)', "A chart dependency is missing or out of date."),
        (r'admission webhook .* denied', 'An admission webhook denied a resource.'),
        (r'chart requires kubeVersion', "The cluster's Kubernetes version is outside the chart's range."),
        (r'has no deployed releases', 'The release has no deployed revision to upgrade.'),
    ]
    matches = [message for pattern, message in patterns if re.search(pattern, log, re.I)]
    if not matches:
        matches = ['Helm failed with an unclassified error.']
    line = helm_error_line(log)
    return matches + ([f'Helm said: {line}'] if line else [])


def main():
    action, *args = sys.argv[1:]
    environment = os.environ.get("DELIVERY_ENVIRONMENT", "dev")
    namespace(environment)
    images = None
    if environment == "staging":
        from staging import evidence
        record = evidence(os.environ["STAGING_EVIDENCE_FILE"], os.environ["SOURCE_COMMIT"],
                          allow_first_install=os.environ.get("DELIVERY_ACTION") == "fresh-install")
        images = record["registry"]["images"]
        os.environ["ECR_REGISTRY"] = record["registry"]["registry"]
        os.environ["IMAGE_TAG"] = record["registry"]["sourceCommit"][:12]
    elif action in ('prepare', 'validate', 'provenance', 'outcome', 'attempt'):
        images = registry_provenance(os.environ['ECR_REGISTRY'], os.environ['IMAGE_TAG'], os.environ.get('SOURCE_COMMIT', ''))
    migrate_identity = os.environ.get("APPLY_COMMONS_IDENTITY", "false") == "true"
    if environment == "staging" and migrate_identity:
        raise ValueError("Dev Commons identity migration cannot be used for staging")
    if migrate_identity:
        # No environment drift allowed through a broad guard bypass. Evidence is
        # bound to the checked-in values and expires after one hour.
        import importlib.util
        spec = importlib.util.spec_from_file_location("identity", Path(__file__).resolve().parents[2] / "scripts/operations/identity/check.py")
        identity = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(identity)
        identity.evidence(os.environ["IDENTITY_EVIDENCE_FILE"])
    if action in ("status", "complete", "upgrade-mode"):
        status = load(args[0])
        state = release_status(status, require_deployed=action == "complete", environment=environment)
        if action == "upgrade-mode":
            print("recovery" if state == "failed" else "normal")
            return
        print(f"Helm revision {status['version']}: {state}")
    elif action == "unchanged":
        unchanged_release(load(args[0]), load(args[1]), environment)
    elif action == "diagnose":
        for message in upgrade_diagnostic(Path(args[0]).read_text(encoding="utf-8", errors="replace")):
            print("Helm diagnostic: " + message)
    elif action in ("provenance", "outcome", "attempt"):
        commit = os.environ.get("SOURCE_COMMIT", "")
        if environment == "dev":
            images = registry_provenance(os.environ["ECR_REGISTRY"], os.environ["IMAGE_TAG"], commit)
        if action == 'attempt':
            if environment not in OAN_ENVIRONMENTS:
                raise ValueError('OAN attempt record requires an OAN environment')
            from oan_chart import profile
            Path(args[0]).write_text(json.dumps({'component': RELEASE, 'namespace': namespace(environment),
                'sourceCommit': commit, 'images': images, 'chart': profile(environment),
                'helmRevision': None, 'outcome': 'not-completed',
                'verification': 'deployment-did-not-complete-all-gates'}) + '\n', encoding='utf-8')
        if action == "outcome":
            if environment in OAN_ENVIRONMENTS:
                from oan_chart import profile
            status = load(args[0])
            release_status(status, require_deployed=True, environment=environment)
            Path(args[1]).write_text(json.dumps({"component": RELEASE, "namespace": namespace(environment),
                                           "sourceCommit": commit, "images": images,
                                           "helmRevision": status["version"], "outcome": "deployed",
                                           **({"chart": profile(environment), "verification": "preservation-rollout-schema-passed"} if environment in OAN_ENVIRONMENTS else {})}) + "\n", encoding="utf-8")
    elif action in ("prepare", "prepare-fresh"):
        # prepare-fresh: first install from the reviewed environment values; nothing is installed yet.
        fresh = action == "prepare-fresh"
        result = prepare(load(args[0]), [] if fresh else documents(args[1]), os.environ["ECR_REGISTRY"], os.environ["IMAGE_TAG"],
                         migrate_identity, environment, images, fresh=fresh)
        Path(args[2]).write_text(yaml.safe_dump(result, sort_keys=False), encoding="utf-8")
    elif action in ("validate", "validate-fresh"):
        fresh = action == "validate-fresh"
        validate([] if fresh else documents(args[0]), documents(args[1]), os.environ["ECR_REGISTRY"], os.environ["IMAGE_TAG"],
                 migrate_identity, environment, images, fresh=fresh,
                 values=load(os.environ["OAN_VALUES_FILE"]) if environment == "dev" else None)
    else:
        raise ValueError("Unknown deployment action")
    print(f"PASS: {environment} deployment {action}")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        raise SystemExit(1)
    except (KeyError, IndexError, OSError, yaml.YAMLError):
        print("FAIL: malformed or missing deployment input; private values were not printed", file=sys.stderr)
        raise SystemExit(1)
