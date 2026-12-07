#!/usr/bin/env python3
"""Build optional services independently, promote digests, preserve release ownership.

Private subprocess output and release values never enter the outcome artifact.
Exit 2 means optional failures (Jenkins UNSTABLE); configuration errors exit 1.
"""
from __future__ import annotations

import argparse
import copy
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tarfile
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ci/services"))
sys.path.insert(0, str(ROOT / "ci"))
from environments import connector_settings, namespace as environment_namespace, validate_cluster
sys.path.insert(0, str(ROOT / "ci/deploy"))
sys.path.insert(0, str(ROOT / "scripts/operations/connector"))
MANIFEST = ROOT / "ci/services/catalogue.yaml"
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
NAME = re.compile(r"[a-z][a-z0-9-]{0,62}")


class ServiceError(Exception):
    """Deliberately contains only a fixed safe error category."""

    def __init__(self, reason, provenance=None):
        super().__init__(reason)
        self.provenance = provenance or {}


class SkipService(Exception):
    pass


DOCKER_STEPS = ("build", "run", "push", "pull", "exec", "network")


def command(args, cwd=None, input=None):
    # No shell expansion; Git/Helm output may contain credentials or private values.
    try:
        result = subprocess.run(args, cwd=cwd, input=input, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=1800)
    except (OSError, subprocess.TimeoutExpired):
        raise ServiceError("tool-unavailable-or-timeout") from None
    if result.returncode:
        if re.search(r"AccessDenied|Unauthorized|forbidden|authentication failed|permission denied", result.stderr, re.I):
            raise ServiceError("tool-authentication-or-authorization-failed")
        # docker push answers a missing ECR repository with "name unknown" rather than the AWS exception name.
        if "RepositoryNotFoundException" in result.stderr or re.search(r"name unknown|repository with name \S+ does not exist", result.stderr, re.I):
            raise ServiceError("image-repository-missing")
        if "LifecyclePolicyNotFoundException" in result.stderr:
            raise ServiceError("lifecycle-policy-missing")
        if Path(args[0]).stem == "helm":
            from deployment import upgrade_diagnostic
            raise ServiceError("command-failed-helm", {
                "diagnostics": upgrade_diagnostic(result.stdout + "\n" + result.stderr),
            })
        if Path(args[0]).name == "docker" and len(args) > 1 and args[1] in DOCKER_STEPS:
            # A fixed word from our own arguments, so a failed image build, test run or push can be told apart; the
            # tool's own first error line goes into the diagnostics, masked, as for Helm.
            raise ServiceError("command-failed-docker-" + args[1], {
                "diagnostics": docker_diagnostic(result.stderr + "\n" + result.stdout),
            })
        raise ServiceError("command-failed-" + Path(args[0]).name)
    return result.stdout


DOCKER_ERROR = re.compile(r"error|denied|invalid|failed|unknown|not found|cannot|refused", re.I)


def docker_diagnostic(log):
    """What a failed docker step said: a class for the known cases, then its first error line, masked (deployment.masked)
    and cut to 600 characters. Other output lines are never echoed."""
    from deployment import _ERROR_LINE_LIMIT, masked

    said = []
    if re.search(r"tag invalid|already exists .* cannot be overwritten|repository is immutable", log, re.I):
        said.append("The tag is already taken in an immutable ECR repository: this build pushed it, or another image "
                    "was pushed under the same tag first.")
    line = next((line.strip() for line in log.splitlines() if DOCKER_ERROR.search(line)), None)
    if line:
        line = masked(line)
        said.append("Docker said: " + (line if len(line) <= _ERROR_LINE_LIMIT else line[:_ERROR_LINE_LIMIT] + "…"))
    return said or ["Docker failed without an error line."]


def relative_file(root, path):
    if not isinstance(path, str) or not path:
        raise ServiceError("missing-application-layout")
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ServiceError("path-outside-source")
    return candidate


def image_specs(component):
    return component.get("images") or {"main": {"dockerfile": component["dockerfile"],
                                               "context": component.get("context", "."),
                                               "imageValues": [component["imageValues"]]}}


def configuration(path=MANIFEST, environment="dev"):
    if environment not in ("dev", "staging"):
        raise ValueError("Unknown environment")
    items = yaml.safe_load(path.read_text(encoding="utf-8"))["oanAddons"]["components"]
    seen = set()
    for item in items:
        for field in ("name", "release", "namespace"):
            if not NAME.fullmatch(item[field]):
                raise ValueError("Invalid component/release/namespace")
        if item["namespace"] != "farmer":
            raise ValueError("Farmer coordination must stay in the farmer namespace")
        if item["name"] in seen:
            raise ValueError("Duplicate component")
        seen.add(item["name"])
        if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git", item["repository"]):
            raise ValueError("Expected a credential-free GitHub repository URL")
        if item.get("chartSource") is not None and not (
            item.get("chartSource") == "registry"
            and item["name"] == "farmer-registry-dashboard"
            and item["chart"] == "helm/farmer-registry-dashboard"
        ):
            raise ValueError("Only the Farmer dashboard UI may use the registry chart source")
        embedded = item.get("kind") == "registry-dashboard-api"
        if embedded and any(item.get(key) != value for key, value in {
            "name": "farmer-registry-dashboard-api", "release": "farmer-registry",
            "repository": "https://github.com/Centre-for-Open-Societal-Systems/farmer-registry-dashboard-api.git",
            "chart": "helm/openg2p-farmer-registry", "imageValues": "dashboardApi.image",
            "imageRepository": "eoan/farmer-registry/dashboard-api",
        }.items()):
            raise ValueError("Dashboard API must retain its Farmer chart ownership")
        if item["release"] in ("commons", "commons-services", "farmer-connector") or (item["release"] == "farmer-registry" and not embedded):
            raise ValueError("Optional service must not adopt an existing shared/Registry/old connector release")
        if item.get("imageRepository") and not re.fullmatch(r"eoan/[a-z0-9/-]+", item["imageRepository"]):
            raise ValueError("Invalid image repository")
    if environment == "staging":
        items = copy.deepcopy(items)
        for item in items:
            item["namespace"] = environment_namespace("staging")
    return items


def configuration_hash():
    # Delivery metadata owns the catalogue independently of chart source.
    # Hash semantics remain the exact existing oanAddons JSON contract.
    addons = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["oanAddons"]
    return hashlib.sha256(json.dumps(addons, sort_keys=True).encode()).hexdigest()


def branch(environment, component):
    if environment not in ("dev", "staging"):
        raise ValueError("Unknown environment")
    return component.get("sourceBranch") or {"dev": "develop", "staging": "staging"}[environment]


def checkout(component, environment, destination, run=command, commit=None):
    repo = component["repository"]
    # A component may pin an exact upstream commit (sourceCommit) instead of following a branch.
    commit = commit or component.get("sourceCommit")
    if commit is None:
        wanted = branch(environment, component)
        # ls-remote --exit-code returns 2 ONLY for no matching reference.
        # Network/auth errors must not be reported as missing code.
        try:
            result = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", repo,
                                     "refs/heads/" + wanted], capture_output=True, text=True, timeout=90)
        except (OSError, subprocess.TimeoutExpired):
            raise ServiceError("source-unavailable") from None
        if result.returncode == 2:
            raise SkipService("missing-branch")
        if result.returncode:
            raise ServiceError("source-authentication-or-network")
        lines = result.stdout.splitlines()
        if len(lines) != 1 or not SHA.fullmatch(lines[0].split()[0]):
            raise ServiceError("invalid-source-revision")
        commit = lines[0].split()[0]
    if not SHA.fullmatch(commit):
        raise ServiceError("invalid-source-revision")
    destination.mkdir(parents=True)
    run(["git", "init", "--quiet", str(destination)])
    run(["git", "-C", str(destination), "remote", "add", "origin", repo])
    run(["git", "-C", str(destination), "fetch", "--quiet", "--depth", "1", "origin", commit])
    run(["git", "-C", str(destination), "checkout", "--quiet", "--detach", "FETCH_HEAD"])
    if run(["git", "-C", str(destination), "rev-parse", "HEAD"]).strip() != commit:
        raise ServiceError("source-revision-changed")
    return commit


def layout(component, source, *, chart_required=True):
    dockerfile = relative_file(source, component["dockerfile"])
    chart_root = ROOT if component.get("kind") == "registry-dashboard-api" or component.get("chartSource") == "registry" else source
    chart = relative_file(chart_root, component["chart"])
    if not dockerfile.is_file() or (chart_required and not (chart / "Chart.yaml").is_file()):
        raise SkipService("missing-application-files")
    if not component.get("imageValues"):
        raise SkipService("unverified-upstream-image-values")
    for spec in image_specs(component).values():
        if not relative_file(source, spec["dockerfile"]).is_file() or not relative_file(source, spec["context"]).is_dir():
            raise SkipService("missing-application-files")
    if not chart_required:
        return dockerfile, None
    chart_metadata = yaml.safe_load((chart / "Chart.yaml").read_text(encoding="utf-8"))
    if chart_metadata.get("dependencies") and not (chart / "Chart.lock").is_file():
        raise ServiceError("chart-dependencies-not-locked")
    if component.get("kind") == "connector":
        module_spec = importlib.util.spec_from_file_location("connector_chart_signing", ROOT / "scripts/operations/connector/chart_signing.py")
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
        module.apply(chart)
    return dockerfile, chart


def chart_hash(chart):
    """Bind promotion/rehearsal to chart contents, excluding downloaded deps."""
    digest = hashlib.sha256()
    for file in sorted(chart.rglob("*")):
        if file.is_file() and not {"charts", "__pycache__", ".pytest_cache", ".git"}.intersection(file.relative_to(chart).parts):
            digest.update(file.relative_to(chart).as_posix().encode())
            digest.update(file.read_bytes())
    return digest.hexdigest()


def dashboard_chart_provenance():
    """Bind dev API promotion to the Registry's approved OAN chart and renderer."""
    from oan_chart import profile
    pin = profile()
    if any(pin.get(key) != value for key, value in {
        "name": "openg2p-farmer-registry",
        "environment": "dev", "namespace": "farmer", "release": "farmer-registry",
    }.items()):
        raise ServiceError("dashboard-api-approved-chart-profile-mismatch")
    return {"name": pin["name"], "version": pin["version"], "sha256": pin["sha256"],
            "rendererHash": chart_hash(ROOT / "ci/deploy")}



def central_provenance(component, environment):
    if environment != "dev":
        return None
    if component.get("kind") == "registry-dashboard-api":
        return dashboard_chart_provenance()
    if component.get("chartSource") == "registry":
        from central_chart import profile
        return profile()
    return None


def provenance_hash(provenance):
    return hashlib.sha256(json.dumps(provenance, sort_keys=True).encode()).hexdigest()


@contextmanager
def selected_chart(component, environment, source):
    provenance = central_provenance(component, environment)
    if provenance is None:
        _, chart = layout(component, source)
        yield chart, chart_hash(chart), None
        return
    layout(component, source, chart_required=False)
    if component.get("kind") == "registry-dashboard-api":
        # prepare_dashboard_chart verifies the real archive before rendering;
        # build provenance binds that immutable package and OAN renderer now.
        yield None, provenance_hash(provenance), provenance
    else:
        from central_chart import download
        with tempfile.TemporaryDirectory(prefix="farmer-dashboard-chart-") as state:
            try:
                chart = download(state)
            except (OSError, ValueError, tarfile.TarError) as exc:
                raise ServiceError("dashboard-ui-approved-chart-download-or-checksum-failed") from exc
            yield chart, provenance_hash(provenance), provenance


def built_chart_archive(name):
    """The archive next to OAN_BUILT_CHART_PIN (built-chart/ of ci/deploy/package_chart.py), by its exact name."""
    archive = Path(os.environ.get("OAN_BUILT_CHART_PIN", "")).with_name(name)
    if not os.environ.get("OAN_BUILT_CHART_PIN") or not archive.is_file():
        raise ValueError("Built chart archive missing")
    return archive


def prepare_dashboard_chart(state, values, before, installed_chart):
    """Render the installed OAN chart with its existing bounded compatibility fixes."""
    from oan_chart import profile, verify
    from deployment import reconcile_dev
    pin = profile()
    provenance = dashboard_chart_provenance()
    if installed_chart != provenance["name"] + "-" + provenance["version"]:
        raise ServiceError("dashboard-api-installed-chart-mismatch")
    archive = state / (pin["name"] + "-" + pin["version"] + ".tgz")
    try:
        if "repository" in pin:
            with urllib.request.urlopen(pin["repository"] + archive.name, timeout=30) as response:
                content = response.read(20 * 1024 * 1024 + 1)
        else:
            # A develop build's own chart (OAN_BUILT_CHART_PIN) is not published yet: read the archive it packaged.
            content = built_chart_archive(archive.name).read_bytes()
        if len(content) > 20 * 1024 * 1024:
            raise ValueError("Chart archive too large")
        archive.write_bytes(content)
        verify(archive)
    except (OSError, ValueError):
        raise ServiceError("dashboard-api-approved-chart-download-or-checksum-failed") from None
    selected_image = copy.deepcopy(values["dashboardApi"]["image"])
    # Null must also suppress any packaged digest default; the selected tag
    # already contains the verified digest for repository:tag@digest rendering.
    selected_image["digest"] = None
    previous_archive = os.environ.get("OAN_CHART_ARCHIVE")
    try:
        os.environ["OAN_CHART_ARCHIVE"] = str(archive)
        reconcile_dev(values, before)
    finally:
        if previous_archive is None:
            os.environ.pop("OAN_CHART_ARCHIVE", None)
        else:
            os.environ["OAN_CHART_ARCHIVE"] = previous_archive
    # General Registry reconciliation intentionally preserves the installed API
    # image. Restore this promotion's selected image after that preservation pass.
    values["dashboardApi"]["image"] = selected_image
    renderer = state / "approved-dashboard-renderer"
    renderer.write_text(
        "#!" + sys.executable + "\nimport sys,yaml\n"
        "sys.path.insert(0," + repr(str(ROOT / "ci/deploy")) + ")\n"
        "from oan_chart import verify\nfrom oan_compat import render\n"
        "try:\n"
        " verify(" + repr(str(archive)) + ")\n"
        " with open(" + repr(str(state / "values.yaml")) + ") as stream: values=yaml.safe_load(stream)\n"
        " documents=[d for d in yaml.safe_load_all(sys.stdin) if d and d.get('kind')!='Job']\n"
        " yaml.safe_dump_all(render(documents,values),sys.stdout)\n"
        "except Exception:\n sys.exit('Approved dashboard renderer rejected input')\n")
    renderer.chmod(0o700)
    return archive, renderer


def dashboard_hook_rehearsal(component, environment, record, chart, registry, run):
    tools = os.environ.get("COORDINATOR_IMAGE", "")
    if not re.fullmatch(r"oan-ci/services:[a-f0-9]{12}", tools) and not (
            tools.startswith("oan-ci/services:") and BUILD_TAG.fullmatch(tools.split(":", 1)[1])):
        raise ServiceError("dashboard-hook-rehearsal-tools-required")
    values_file = ROOT / "helm/environments" / environment / "services" / (component["name"] + ".yaml")
    overrides = yaml.safe_load(values_file.read_text(encoding="utf-8")) or {}
    settings = overrides.pop("_coordination", {})
    if environment != "dev" or settings.get("namespace") != "farmer":
        raise ServiceError("dashboard-hook-rehearsal-environment-mismatch")
    directory = ROOT / "scripts/operations/dashboard"
    try:
        result = json.loads(run([sys.executable, str(directory / "rehearse.py"),
                                artifact(component, record, registry), tools, str(chart), str(values_file)]))
    except (ServiceError, ValueError):
        raise ServiceError("dashboard-hook-rehearsal-failed") from None
    if not isinstance(result, dict):
        raise ServiceError("dashboard-hook-rehearsal-failed")
    result.update(commit=record["commit"], digest=record["digest"], chartHash=record["chartHash"],
                  environment=environment, valuesHash=hashlib.sha256(json.dumps(overrides, sort_keys=True).encode()).hexdigest(),
                  harnessHash=chart_hash(directory))
    reviewed = dict(record, hookRehearsal=result)
    rehearsal(component, environment, reviewed, overrides)
    return result


IMAGE_PATH = "eoan/farmer-registry/"
LEGACY_IMAGE_PATH = "openg2p/farmer-registry/"
# The build version of the Farmer develop build that runs this coordinator (ci/deploy/image_names.py tag): every
# service image of that build is tagged with it, as the registry images are (oan-helm docs/release/naming-standard.md).
BUILD_TAG = re.compile(r"\d+\.\d+\.\d+-[a-z0-9]+(?:-[a-z0-9]+)*\.[1-9]\d*")


def image_repository(component, suffix):
    """eoan/farmer-registry/<image>: the service images carry no platform suffix (they are not built on it)."""
    return component.get("imageRepository", IMAGE_PATH + component["name"] + suffix)


def legacy_image_repository(component, suffix):
    """The repository before the eoan names, which records of earlier builds still name."""
    return image_repository(component, suffix).replace(IMAGE_PATH, LEGACY_IMAGE_PATH, 1)


def build_tag(commit, overlays=None):
    """IMAGE_TAG of this build when the pipeline sets one, else the older <commit12>[-<overlay hash12>] tag.

    ECR repositories under eoan/ have immutable tags: a commit tag would be pushed again by the next build of the same
    service commit and refused, while a build version is new on every build.
    """
    tag = os.environ.get("IMAGE_TAG", "")
    if BUILD_TAG.fullmatch(tag):
        return tag
    tag = commit[:12]
    if overlays:
        tag += "-" + hashlib.sha256(json.dumps(overlays, sort_keys=True).encode()).hexdigest()[:12]
    return tag


def ensure_image_repository(name, template, run):
    """Create a missing ECR repository with the naming standard's settings (ci/build/ecr_repository.py: immutable tags,
    scan on push, AES256, the owner and naming tags) and the lifecycle policy of `template`, the image's repository
    before the eoan names. Nothing else is read from `template`: an old MUTABLE repository makes no MUTABLE eoan one."""
    sys.path.insert(0, str(ROOT / "ci/build"))
    import ecr_repository

    def call(args):
        try:
            return run(["aws", "ecr"] + args[:1] + ["--region", ecr_repository.REGION] + args[1:])
        except ServiceError as error:
            if str(error) in ("image-repository-missing", "lifecycle-policy-missing"):
                raise ecr_repository.Missing() from None
            raise

    return ecr_repository.ensure(name, template, call)


def build_image(component, role, spec, commit, source, registry, run, tag=None):
    suffix = "-" + role if component.get("images") else ""
    repository = registry + "/" + image_repository(component, suffix)
    tag = tag or commit[:12]
    image = repository + ":" + tag
    upstream_image = image + "-upstream" if spec.get("overlay") else image
    run(["docker", "build", "--label", "org.opencontainers.image.source=" + component["repository"],
         "--label", "org.opencontainers.image.revision=" + commit,
         "-f", str(relative_file(source, spec["dockerfile"])), "-t", upstream_image, str(relative_file(source, spec["context"]))])
    rehearsal_result = None
    if spec.get("overlay"):
        overlay = relative_file(ROOT, spec["overlay"])
        # An overlay that copies from the repository root names that root as its context.
        context = ROOT if spec.get("overlayContext") == "repository" else overlay
        run(["docker", "build", "--build-arg", "UPSTREAM_IMAGE=" + upstream_image,
             "--label", "org.opencontainers.image.source=" + component["repository"],
             "--label", "org.opencontainers.image.revision=" + commit,
             "--label", "org.openg2p.overlay.sha256=" + chart_hash(overlay),
             "-f", str(overlay / "Dockerfile"), "-t", image, str(context)])
        runtime_test = ROOT / "test/runtime/test_connector_media.py"
        rehearsal = ROOT / "scripts/operations/connector/rehearse.py"
        if role == "api" and runtime_test.is_file():
            run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "python",
                 "-v", str(runtime_test) + ":/tests/test_media.py:ro", image, "/tests/test_media.py"])
        # The schema rehearsal runs the connector's Python code; the UI role is a static web image without it.
        if role == "api" and rehearsal.is_file():
            rehearsal_result = json.loads(run([sys.executable, str(rehearsal), image]).strip().splitlines()[-1])
            if not all(rehearsal_result.get(name) is True for name in ("schemaRerun", "failedDdlRolledBack", "failureRecovery", "duplicateSentOnce", "failedBoundaryRetried", "rollbackReconciled", "pollTimestampPersisted", "isolatedDatabases")):
                raise ServiceError("connector-schema-rehearsal-failed")
    try:
        pushed = run(["docker", "push", image])
    except ServiceError as error:
        if str(error) != "image-repository-missing" or not suffix:
            raise
        # A role image (-api, -ui) whose repository was never made: create it like the component's own one, push again.
        ensure_image_repository(image_repository(component, suffix), legacy_image_repository(component, ""), run)
        pushed = run(["docker", "push", image])
    matches = re.findall(r"digest: (sha256:[0-9a-f]{64})\b", pushed)
    if len(set(matches)) != 1:
        raise ServiceError("missing-pushed-digest")
    digest = matches[0]
    published = run(["aws", "ecr", "describe-images", "--region", "ap-south-1",
                  "--repository-name", image_repository(component, suffix),
                  "--image-ids", "imageDigest=" + digest, "--query", "imageDetails[0].imageDigest",
                  "--output", "text"]).strip()
    if published != digest:
        raise ServiceError("missing-published-digest")
    result = {"repository": repository, "tag": tag, "digest": digest}
    if rehearsal_result:
        result["rehearsal"] = rehearsal_result
    return result


def build(component, environment, source, registry, run=command):
    commit = checkout(component, environment, source, run)
    try:
        return _build_resolved(component, environment, source, registry, commit, run)
    except (SkipService, ServiceError) as error:
        # Chart selection happens before an image exists. Preserve the resolved
        # source revision on these failures, just as for later build failures.
        if not getattr(error, "provenance", None):
            error.provenance = {"commit": commit}
        raise


def _build_resolved(component, environment, source, registry, commit, run):
    with selected_chart(component, environment, source) as (chart, selected_hash, provenance):
        built = {}
        hook_review = None
        try:
            if component.get("kind") == "registry-dashboard-api":
                run(["bash", str(ROOT / "ci/dashboard/verify-api.sh"), str(source)])
            if component.get("chartSource") == "registry":
                run(["bash", str(ROOT / "ci/dashboard/verify-source.sh"), str(source)])
            overlays = {role: chart_hash(relative_file(ROOT, spec["overlay"]))
                        for role, spec in image_specs(component).items() if spec.get("overlay")}
            tag = build_tag(commit, overlays)
            for role, spec in image_specs(component).items():
                built[role] = build_image(component, role, spec, commit, source, registry, run, tag)
            if environment == "dev" and component.get("chartSource") == "registry":
                selected = dict(next(iter(built.values())), commit=commit, chartHash=selected_hash)
                hook_review = dashboard_hook_rehearsal(component, environment, selected, chart, registry, run)
        except (SkipService, ServiceError) as error:
            error.provenance = {"commit": commit}
            if built:
                error.provenance["images"] = built
            raise
        primary = next(iter(built.values()))
        result = dict(primary, commit=commit, chartHash=selected_hash)
        if provenance is not None:
            result["deploymentChart"] = provenance
        if hook_review:
            result["hookRehearsal"] = hook_review
        if component.get("images"):
            result["images"] = built
        if overlays:
            result["overlayHashes"] = overlays
        return result


def docs(text):
    return [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]


def pod(doc):
    spec = doc.get("spec", {})
    if doc.get("kind") == "CronJob":
        spec = spec.get("jobTemplate", {}).get("spec", {})
    return spec.get("template", {}).get("spec", {})


# Release values renamed from coss* to oan* (#234). The chart overlays and this module read the oan* names
# only (chart_signing.py: .Values.oanSigning, .Values.oanQueue; release_handoff.py: oanRoutingTarget and
# oanCutover), so a release installed before the rename rendered nothing for them, or failed to render
# (.Values.oanSigning.enabled on a nil map). The upgrade saves the values under the new names.
RENAMED_VALUES = {"cossSigning": "oanSigning", "cossQueue": "oanQueue", "cossRoutingTarget": "oanRoutingTarget",
                  "cossCutover": "oanCutover"}


def current_value_names(values):
    """The release's saved values with the pre-rename keys under their oan* names; a key already saved
    under the new name wins, and the old one is dropped either way."""
    values = dict(values or {})
    for old, new in RENAMED_VALUES.items():
        if old in values:
            value = values.pop(old)
            values.setdefault(new, value)
    return values


def guard(before, after, namespace, image, release=None):
    """An optional update may change its image, never discard existing resources."""
    expected_images = {image} if isinstance(image, str) else set(image)
    def index(items):
        result = {}
        for d in items:
            key = d["kind"], d["metadata"]["name"]
            if key in result:
                raise ServiceError("duplicate-resource")
            if d["metadata"].get("namespace", namespace) != namespace:
                raise ServiceError("cross-namespace-resource")
            if release and key[1] != release and not key[1].startswith(release + "-"):
                raise ServiceError("shared-resource-name")
            if d["kind"] in ("Namespace", "ClusterRole", "ClusterRoleBinding", "PersistentVolume", "CustomResourceDefinition"):
                raise ServiceError("shared-resource")
            result[key] = d
        return result
    old, new = index(before), index(after)
    for key, previous in old.items():
        if key[0] == "Job" or previous.get("metadata", {}).get("annotations", {}).get("helm.sh/hook"):
            continue
        if key not in new:
            raise ServiceError("resource-removal")
        current = new[key]
        # Only workload images and checksum annotations may change on an upgrade.
        if key[0] in ("Deployment", "StatefulSet", "DaemonSet", "CronJob"):
            a, b = copy.deepcopy(previous["spec"]), copy.deepcopy(current["spec"])
            for spec in (a, b):
                template = spec.get("jobTemplate", {}).get("spec", spec).get("template", {})
                annotations = template.get("metadata", {}).get("annotations", {})
                for name in list(annotations):
                    if name.startswith("checksum/"):
                        del annotations[name]
                for container in template.get("spec", {}).get("containers", []):
                    container.pop("image", None)
            if a != b:
                raise ServiceError("workload-config-or-storage-changed")
        elif previous.get("spec", previous.get("data")) != current.get("spec", current.get("data")):
            raise ServiceError("routing-storage-or-config-changed")
    images = [c["image"] for d in new.values() for c in pod(d).get("containers", [])
              if d["kind"] != "Job"]
    if not expected_images.issubset(images):
        raise ServiceError("digest-image-not-rendered")
    for key in old.keys() & new.keys():
        previous = {c["name"]: c.get("image") for c in pod(old[key]).get("containers", [])}
        for c in pod(new[key]).get("containers", []):
            if c.get("image") != previous.get(c["name"]) and c.get("image") not in expected_images:
                raise ServiceError("unexpected-image-change")


def paused_connector(manifest):
    """No automatic process may run until upstream workers are identified."""
    for d in manifest:
        kind = d["kind"]
        if kind == "CronJob" and d["spec"].get("suspend") is not True:
            raise ServiceError("connector-scheduler-active")
        if kind in ("Deployment", "StatefulSet") and d["spec"].get("replicas", 1) != 0:
            raise ServiceError("connector-process-active")
        if kind in ("Job", "DaemonSet"):
            raise ServiceError("connector-job-requires-rehearsal")


def signing_preparation_before(before, after, environment="dev"):
    """Allow only the reviewed signing env addition while every process is stopped."""
    paused_connector(before)
    paused_connector(after)
    result = copy.deepcopy(before)
    expected = {
        "CONNECTOR_REQUIRE_SIGNING": {"value": "true"},
        "CONNECTOR_SIGNING_ENABLED": {"value": "true"},
        "CONNECTOR_SIGNING_ALGORITHM": {"value": "RS256"},
        "CONNECTOR_SIGNING_ISSUER": {"value": "farmer-partner"},
        "CONNECTOR_SIGNING_KEY_ID": {"value": "farmer-connector-v2-52da0fc34e90"},
        "CONNECTOR_SIGNING_PRIVATE_KEY_PEM": {"valueFrom": {"secretKeyRef": {"name": "farmer-connector-v2-signing", "key": "private-key.pem"}}},
    }
    if environment == "staging":
        # The reviewed staging values name the isolated database, queue and signing key.
        reviewed = yaml.safe_load((ROOT / "helm/environments/staging/services/registry-connector.yaml").read_text(encoding="utf-8"))
        expected["CONNECTOR_SIGNING_KEY_ID"] = {"value": reviewed["oanSigning"]["keyId"]}
        expected["CONNECTOR_SIGNING_PRIVATE_KEY_PEM"] = {"valueFrom": {"secretKeyRef": {"name": reviewed["oanSigning"]["secret"], "key": "private-key.pem"}}}
        expected["CONNECTOR_CELERY_QUEUE"] = {"value": reviewed["oanQueue"]}
        for document in after:
            if document["kind"] != "Deployment" or document["metadata"]["name"].endswith("-ui"):
                continue
            for container in pod(document).get("containers", []):
                env = {e["name"]: e for e in container.get("env", [])}
                required = dict(expected, CONNECTOR_DB_DBNAME={"value": reviewed["global"]["connectorDB"]},
                                CONNECTOR_DB_USERNAME={"value": reviewed["global"]["connectorDBUser"]},
                                CONNECTOR_DB_PASSWORD={"valueFrom": {"secretKeyRef": {"name": reviewed["global"]["connectorDBSecret"], "key": "password"}}})
                if any(env.get(k) != dict(name=k, **v) for k, v in required.items()):
                    raise ServiceError("staging-connector-isolation-or-signing-mismatch")
    newer = {(d["kind"], d["metadata"]["name"]): d for d in after}
    for document in result:
        if document["kind"] != "Deployment" or document["metadata"]["name"].endswith("-ui"):
            continue
        current = newer[(document["kind"], document["metadata"]["name"])]
        for old, new in zip(pod(document)["containers"], pod(current)["containers"]):
            env = {e["name"]: e for e in new.get("env", [])}
            if any(env.get(name) != dict(name=name, **value) for name, value in expected.items()):
                raise ServiceError("connector-signing-config-not-verified")
            existing = {e["name"] for e in old.get("env", [])}
            old.setdefault("env", []).extend(e for e in new["env"] if e["name"] in expected and e["name"] not in existing)
    return result


ADMIN_AUTH_ENV = {"issuer": "CONNECTOR_ADMIN_AUTH_ISSUER", "jwksUrl": "CONNECTOR_ADMIN_AUTH_JWKS_URL",
                  "clientId": "CONNECTOR_ADMIN_AUTH_CLIENT_ID", "role": "CONNECTOR_ADMIN_AUTH_ROLE",
                  "uiClientId": "CONNECTOR_ADMIN_AUTH_UI_CLIENT_ID"}


def admin_auth_preparation_before(before, after, admin_auth):
    """Allow only the reviewed connector admin login env (adminAuth, rendered by chart_signing) as a change.

    The connector image refuses every admin route (503) until it knows its issuer, so the reviewed adminAuth
    must reach the release even while it only takes image-only rollouts. Every container that renders any
    CONNECTOR_ADMIN_AUTH_* entry must render exactly the reviewed five; the returned copy of the old manifest
    carries them in the new order, so guard() still refuses any other configuration change.
    """
    if not admin_auth:
        return before
    if not isinstance(admin_auth, dict) or any(not isinstance(admin_auth.get(k), str) or not admin_auth[k].strip()
                                               for k in ADMIN_AUTH_ENV):
        raise ServiceError("connector-admin-auth-not-reviewed")
    expected = {name: {"name": name, "value": admin_auth[key]} for key, name in ADMIN_AUTH_ENV.items()}
    result = copy.deepcopy(before)
    newer = {(d["kind"], d["metadata"]["name"]): d for d in after}
    rendered = False
    for document in result:
        current = newer.get((document["kind"], document["metadata"]["name"]))
        if document["kind"] != "Deployment" or current is None:
            continue
        olds = {c["name"]: c for c in pod(document).get("containers", [])}
        for new in pod(current).get("containers", []):
            env = {e["name"]: e for e in new.get("env", [])}
            if not set(env) & set(expected):
                continue
            if any(env.get(name) != value for name, value in expected.items()):
                raise ServiceError("connector-admin-auth-config-not-verified")
            old = olds.get(new["name"])
            if old is None:
                continue
            rendered = True
            previous = {e["name"]: e for e in old.get("env", [])}
            aligned = [expected[e["name"]] if e["name"] in expected else previous[e["name"]]
                       for e in new.get("env", []) if e["name"] in expected or e["name"] in previous]
            aligned += [e for e in old.get("env", []) if e["name"] not in env]
            old["env"] = aligned
    if not rendered:
        raise ServiceError("connector-admin-auth-not-rendered")
    return result


def dashboard_master_data_before(before, after, overrides):
    """Allow only the reviewed Master Data URL (masterData.url in the dev overlay) as a dashboard UI change.

    The dashboard reads map boundaries and location units from Master Data and fails the map and the
    location filters without MASTER_DATA_URL, so the reviewed address must reach a release that otherwise
    takes image-only rollouts. A container that renders MASTER_DATA_URL must render exactly the reviewed
    value; the returned copy of the old manifest carries it in the new order, so guard() still refuses any
    other configuration change.
    """
    url = (overrides or {}).get("masterData", {}).get("url")
    if url is None:
        return before
    if not isinstance(url, str) or not url.strip():
        raise ServiceError("dashboard-master-data-not-reviewed")
    expected = {"name": "MASTER_DATA_URL", "value": url.strip().rstrip("/")}
    result = copy.deepcopy(before)
    newer = {(d["kind"], d["metadata"]["name"]): d for d in after}
    rendered = False
    for document in result:
        current = newer.get((document["kind"], document["metadata"]["name"]))
        if document["kind"] != "Deployment" or current is None:
            continue
        olds = {c["name"]: c for c in pod(document).get("containers", [])}
        for new in pod(current).get("containers", []):
            entries = [e for e in new.get("env", []) if e.get("name") == expected["name"]]
            if not entries:
                continue
            if entries != [expected]:
                raise ServiceError("dashboard-master-data-config-not-verified")
            old = olds.get(new["name"])
            if old is None:
                continue
            rendered = True
            env = {e["name"]: e for e in new.get("env", [])}
            previous = {e["name"]: e for e in old.get("env", [])}
            aligned = [expected if e["name"] == expected["name"] else previous[e["name"]]
                       for e in new.get("env", []) if e["name"] == expected["name"] or e["name"] in previous]
            aligned += [e for e in old.get("env", []) if e["name"] not in env]
            old["env"] = aligned
    if not rendered:
        raise ServiceError("dashboard-master-data-not-rendered")
    return result


def dashboard_auth(overrides):
    """Only reviewed dev authentication literals may accompany the API image."""
    auth = overrides.get("dashboardApi", {}).get("env", {})
    required = {"AUTH_ENABLED", "AUTH_IAM_URL", "AUTH_AUDIENCE", "AUTH_ROLE"}
    if (not isinstance(auth, dict) or set(auth) != required
            or any(not isinstance(v, str) or not v.strip() for v in auth.values())
            or auth["AUTH_ENABLED"] != "true"):
        raise ServiceError("dashboard-api-reviewed-authentication-required")
    return auth


def guard_dashboard_api(before, after, image, namespace="farmer", auth=None):
    """Allow the API image and reviewed auth literals; preserve all other fields."""
    def index(items):
        result = {}
        for item in items:
            if item["kind"] == "Job":
                continue
            key = item["kind"], item["metadata"]["name"]
            if key in result or item["metadata"].get("namespace", namespace) != namespace:
                raise ServiceError("dashboard-api-resource-identity-changed")
            result[key] = copy.deepcopy(item)
        return result
    if any(item["kind"] == "Job" for item in after):
        raise ServiceError("dashboard-api-must-not-run-setup-jobs")
    old, new = index(before), index(after)
    key = "Deployment", "farmer-registry-dashboard-api"
    if set(old) != set(new) or key not in old:
        raise ServiceError("dashboard-api-existing-ownership-required")
    previous = pod(old[key]).get("containers", [])
    current = pod(new[key]).get("containers", [])
    if len(previous) != 1 or len(current) != 1 or current[0].get("image") != image:
        raise ServiceError("dashboard-api-pinned-image-required")
    current[0]["image"] = previous[0]["image"]
    if auth is not None:
        dashboard_auth({"dashboardApi": {"env": auth}})
        entries = current[0].get("env", [])
        for name, value in auth.items():
            if [e for e in entries if e.get("name") == name] != [{"name": name, "value": value}]:
                raise ServiceError("dashboard-api-authentication-mismatch")
        for container in (previous[0], current[0]):
            container["env"] = [e for e in container.get("env", []) if e.get("name") not in auth]
    if old != new:
        raise ServiceError("dashboard-api-would-change-unrelated-resources")


def isolated_connector(old, new, settings):
    def databases(manifest, variable):
        return {e.get("value") for d in manifest for c in pod(d).get("containers", [])
                for e in c.get("env", []) if e["name"] == variable}
    expected = settings.get("database")
    if not isinstance(expected, str) or not re.fullmatch(r"[a-z][a-z0-9_]+", expected):
        raise ServiceError("isolated-connector-database-required")
    old_names = databases(old, settings.get("oldDatabaseEnv"))
    new_names = databases(new, settings.get("databaseEnv"))
    if not old_names or any(not isinstance(name, str) or not name for name in old_names) or new_names != {expected} or expected in old_names:
        raise ServiceError("connector-database-isolation-unproven")
    def claims(manifest):
        names = {d["metadata"]["name"] for d in manifest if d["kind"] == "PersistentVolumeClaim"}
        names.update(v["persistentVolumeClaim"]["claimName"] for d in manifest
                     for v in pod(d).get("volumes", []) if "persistentVolumeClaim" in v)
        return names
    if claims(old) & claims(new):
        raise ServiceError("connector-storage-is-shared")


def artifact(component, record, registry):
    if not SHA.fullmatch(record.get("commit", "")) or not DIGEST.fullmatch(record.get("digest", "")):
        raise ServiceError("invalid-promotion-artifact")
    suffix = "-" + next(iter(image_specs(component))) if component.get("images") else ""
    if record.get("repository") not in (registry + "/" + image_repository(component, suffix),
                                        registry + "/" + legacy_image_repository(component, suffix)):
        raise ServiceError("promotion-repository-mismatch")
    expected_tag = record["commit"][:12]
    if record.get("overlayHashes"):
        expected_tag += "-" + hashlib.sha256(json.dumps(record["overlayHashes"], sort_keys=True).encode()).hexdigest()[:12]
    if (record.get("tag") != expected_tag and not BUILD_TAG.fullmatch(record.get("tag", ""))) \
            or not re.fullmatch(r"[0-9a-f]{64}", record.get("chartHash", "")):
        raise ServiceError("invalid-promotion-artifact")
    return record["repository"] + ":" + record["tag"] + "@" + record["digest"]


def image_artifacts(component, record, registry):
    primary = artifact(component, record, registry)
    if not component.get("images"):
        return {"main": primary}
    if set(record.get("images", {})) != set(component["images"]):
        raise ServiceError("missing-component-image-digest")
    images = {}
    for role in component["images"]:
        image = record["images"][role]
        if image.get("repository") not in (registry + "/" + image_repository(component, "-" + role),
                                           registry + "/" + legacy_image_repository(component, "-" + role)) \
                or image.get("tag") != record["tag"] or not DIGEST.fullmatch(image.get("digest", "")):
            raise ServiceError("invalid-component-image-digest")
        images[role] = image["repository"] + ":" + image["tag"] + "@" + image["digest"]
    if next(iter(images.values())) != primary:
        raise ServiceError("primary-image-digest-mismatch")
    return images


def rehearsal(component, environment, record, overrides):
    if component.get("chartSource") == "registry" and environment == "dev" and "hookRehearsal" in record:
        review = record["hookRehearsal"]
        expected_jobs = {component["name"] + suffix for suffix in ("-ecr-refresh-init", "-iam-setup", "-chart-smoke")}
        if (not isinstance(review, dict) or review.get("harnessHash") != chart_hash(ROOT / "scripts/operations/dashboard") or
                review.get("noExternalNetwork") is not True or set(review.get("hookJobs", [])) != expected_jobs or
                review.get("fixtureMode") != "loopback-http-sqlite-kubectl-transport-shim"):
            raise ServiceError("dashboard-hook-rehearsal-provenance-mismatch")
    else:
        path = ROOT / "helm/environments" / environment / "services/rehearsals" / (component["name"] + ".json")
        if not path.is_file():
            raise ServiceError("hook-rehearsal-required")
        review = json.loads(path.read_text(encoding="utf-8"))
    expected = {"commit": record["commit"], "digest": record["digest"],
                "chartHash": record["chartHash"], "environment": environment,
                "valuesHash": hashlib.sha256(json.dumps(overrides, sort_keys=True).encode()).hexdigest()}
    if any(review.get(k) != value for k, value in expected.items()):
        raise ServiceError("hook-rehearsal-artifact-mismatch")
    if review.get("isolatedDatabases") is not True or any(
        review.get(k) is not True for k in ("everyEnabledHook", "rerun", "failureRecovery")
    ):
        raise ServiceError("incomplete-hook-rehearsal")


def deploy(component, environment, record, source, registry, run=command):
    images = image_artifacts(component, record, registry)
    approved_dashboard = component.get("kind") == "registry-dashboard-api" and environment == "dev"
    provenance = central_provenance(component, environment)
    if provenance is not None and record.get("deploymentChart") != provenance:
        raise ServiceError("dashboard-api-approved-chart-provenance-mismatch" if approved_dashboard else "dashboard-ui-approved-chart-provenance-mismatch")
    for role, spec in image_specs(component).items():
        if spec.get("overlay") and record.get("overlayHashes", {}).get(role) != chart_hash(relative_file(ROOT, spec["overlay"])):
            raise ServiceError("overlay-changed-since-build")
    checkout(component, environment, source, run, commit=record["commit"])
    with selected_chart(component, environment, source) as (chart, selected_hash, _):
        if selected_hash != record["chartHash"]:
            raise ServiceError("promotion-chart-mismatch")
        # Every environment must have reviewed configuration. Missing config leaves
        # existing deployments untouched; defaults must never select a namespace/IdP.
        values_file = ROOT / "helm/environments" / environment / "services" / (component["name"] + ".yaml")
        if not values_file.is_file():
            raise SkipService("missing-environment-values")
        overrides = yaml.safe_load(values_file.read_text(encoding="utf-8")) or {}
        settings = overrides.pop("_coordination", {})
        if component.get("kind") == "connector":
            connector_settings(environment, settings)
            if environment == "staging":
                if not re.fullmatch(r"[0-9a-f]{64}", record.get("stagingBackupHash", "")):
                    raise ServiceError("reviewed-staging-snapshot-required")
                settings["backupHash"] = record["stagingBackupHash"]
        release, namespace = component["release"], component["namespace"]
        embedded = component.get("kind") == "registry-dashboard-api"
        if settings.get("namespace") != namespace:
            raise ServiceError("environment-namespace-not-verified")
        args = ["-n", namespace]
        # A successful list returning no match is different from an auth/network
        # error. Never fall back to installation after helm status fails.
        matches = json.loads(run(["helm", "list", *args, "--all", "--filter", "^" + release + "$", "-o", "json"]))
        status = None
        if matches:
            status = json.loads(run(["helm", "status", release, *args, "-o", "json"]))
            if status.get("name") != release or status.get("namespace") != namespace or status.get("info", {}).get("status") != "deployed":
                raise ServiceError("existing-deployed-release-required")
            before = docs(run(["helm", "get", "manifest", release, *args]))
            values = current_value_names(yaml.safe_load(run(["helm", "get", "values", release, *args, "-o", "yaml"])))
        else:
            if component.get("allowInstall") is not True:
                raise SkipService("no-existing-release")
            before, values = [], {}
        # A connector that is already serving (cutover phase active) takes image-only rollouts: guard()
        # refuses any other change, the upgrade is atomic, and a failed smoke check rolls it back.
        # Chart, values or hook changes still go through the accepted cutover (connector_cutover.py).
        cutover = values.get("oanCutover") or {}
        active = component.get("kind") == "connector" and cutover.get("phase") == "active"
        if active and not status:
            raise ServiceError("active-connector-release-missing")
        auth = dashboard_auth(overrides) if approved_dashboard else None
        if not active:
            # An active connector keeps its live values; the reviewed overrides describe the paused
            # cutover preparation (no replicas, no route) and would switch the serving connector off.
            merge(values, overrides)
        else:
            # Values the live release needs because the pinned chart renders them differently from the
            # chart it was installed with (for example the Istio gateway). Reviewed in the environment file.
            merge(values, settings.get("activeValues") or {})
            # The reviewed admin login (admin_auth_preparation_before lets exactly this env through guard()).
            if component.get("kind") == "connector" and overrides.get("adminAuth"):
                values["adminAuth"] = copy.deepcopy(overrides["adminAuth"])
        for role, spec in image_specs(component).items():
            selected = record["images"][role] if component.get("images") else record
            for value_path in spec["imageValues"]:
                target = values
                for part in value_path.split("."):
                    target = target.setdefault(part, {})
                # OCI tag@digest works with existing repository:tag charts.
                target.update(repository=selected["repository"], tag=selected["tag"] + "@" + selected["digest"])
        with tempfile.TemporaryDirectory(prefix="registry-service-values-") as state:
            state = Path(state)
            approved_renderer = None
            if approved_dashboard:
                chart, approved_renderer = prepare_dashboard_chart(state, values, before, matches[0].get("chart"))
            path = state / "values.yaml"
            path.write_text(yaml.safe_dump(values), encoding="utf-8")
            path.chmod(0o600)
            if provenance is None:
                run(["helm", "repo", "add", "openg2p", "https://openg2p.github.io/openg2p-helm"])
                run(["helm", "dependency", "build", str(chart)])
            render_options = []
            if embedded:
                # The parent chart contains regular revision-named setup Jobs as
                # well as hooks. Suppress both for an API image-only deployment.
                renderer = approved_renderer or state / "without-jobs"
                if not approved_renderer:
                    renderer.write_text("#!" + sys.executable + "\nimport sys,yaml\n"
                                        "yaml.safe_dump_all([d for d in yaml.safe_load_all(sys.stdin) if d and d.get('kind') != 'Job'],sys.stdout)\n")
                renderer.chmod(0o700)
                render_options = ["--no-hooks", "--post-renderer", str(renderer)]
            after = docs(run(["helm", "template", release, str(chart), *args, "-f", str(path),
                              "--dry-run=server", *render_options, *(["--is-upgrade"] if status else [])]))
            guard_before = signing_preparation_before(before, after, environment) if component.get("kind") == "connector" and not active else before
            if component.get("kind") == "connector":
                guard_before = admin_auth_preparation_before(guard_before, after, overrides.get("adminAuth"))
            if component.get("chartSource") == "registry":
                guard_before = dashboard_master_data_before(guard_before, after, overrides)
            if embedded:
                guard_dashboard_api(before, after, images["main"], namespace, auth=auth)
            else:
                guard(guard_before, after, namespace, images.values(), release)
            if component.get("kind") == "connector" and not active:
                from connector_cutover import verify_backup
                backup_dir = os.environ.get("CONNECTOR_BACKUP_DIRECTORY")
                if not backup_dir or not (Path(backup_dir) / "backup.json").is_file():
                    raise ServiceError("connector-backup-required")
                if verify_backup(Path(backup_dir), environment) != settings.get("backupHash"):
                    raise ServiceError("connector-backup-integrity-failed")
                old = docs(run(["helm", "get", "manifest", "farmer-connector", *args]))
                isolated_connector(old, after, settings)
                paused_connector(after)
            # New or changed hooks require an isolated rehearsal rather than running
            # unreviewed migrations/setup jobs during an optional image deployment.
            old_hooks = docs(run(["helm", "get", "hooks", release, *args])) if status and not embedded else []
            hooks = [d for d in after if d.get("metadata", {}).get("annotations", {}).get("helm.sh/hook")]
            if active and hooks != old_hooks:
                raise SkipService("active-connector-hook-change-requires-accepted-cutover")
            if (hooks or old_hooks) and not active:
                rehearsal(component, environment, record, overrides)
            if status:
                current = json.loads(run(["helm", "status", release, *args, "-o", "json"]))
                if (current.get("version"), current.get("info", {}).get("status")) != (status.get("version"), "deployed"):
                    raise ServiceError("release-changed-during-preflight")
            elif json.loads(run(["helm", "list", *args, "--all", "--filter", "^" + release + "$", "-o", "json"])):
                raise ServiceError("release-appeared-during-preflight")
            run(["helm", "upgrade", release, str(chart), *args, "-f", str(path),
                 *render_options, *(["--install"] if status is None else []), "--atomic", "--wait", "--wait-for-jobs", "--timeout", "10m"])
        final = json.loads(run(["helm", "status", release, *args, "-o", "json"]))
        if final.get("info", {}).get("status") != "deployed":
            raise ServiceError("release-not-deployed")
        final_manifest = docs(run(["helm", "get", "manifest", release, *args]))
        if active:
            try:
                smoke_check(final_manifest, namespace, args, run)
            except ServiceError:
                run(["helm", "rollback", release, str(status["version"]), *args, "--wait", "--timeout", "10m"])
                raise ServiceError("active-connector-smoke-check-failed-rolled-back") from None
        if embedded:
            guard_dashboard_api(before, final_manifest, images["main"], namespace, auth=auth)
        else:
            final_before = signing_preparation_before(before, final_manifest, environment) if component.get("kind") == "connector" and not active else before
            if component.get("kind") == "connector":
                final_before = admin_auth_preparation_before(final_before, final_manifest, overrides.get("adminAuth"))
            if component.get("chartSource") == "registry":
                final_before = dashboard_master_data_before(final_before, final_manifest, overrides)
            guard(final_before, final_manifest, namespace, images.values(), release)
        return final["version"]


def smoke_check(manifest, namespace, args, run):
    """Every Deployment's readiness endpoint answers 2xx from inside its own pod after the rollout."""
    checked = 0
    for d in manifest:
        if d.get("kind") != "Deployment" or not d.get("spec", {}).get("replicas", 1):
            continue
        for container in pod(d).get("containers", []):
            probe = (container.get("readinessProbe") or container.get("livenessProbe") or {}).get("httpGet")
            if not probe:
                continue
            port = probe.get("port")
            if not isinstance(port, int):
                port = next((p["containerPort"] for p in container.get("ports", []) if p.get("name") == port), None)
            if not isinstance(port, int):
                continue
            url = "http://127.0.0.1:%d%s" % (port, probe.get("path", "/"))
            run(["kubectl", "exec", "-n", namespace, "deploy/" + d["metadata"]["name"], "-c", container["name"], "--",
                 "sh", "-c", "wget -q -O /dev/null %s || curl -fsS -o /dev/null %s || python -c \"import urllib.request;urllib.request.urlopen('%s', timeout=10)\"" % (url, url, url)])
            checked += 1
    if not checked:
        raise ServiceError("active-connector-has-no-checkable-endpoint")


def merge(target, overlay):
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def coordinate(components, action, environment, registry, previous, work, build_fn=build, deploy_fn=deploy):
    records = {}
    # The API image/configuration must be deployed before the UI's authenticated smoke hook.
    for component in sorted(components, key=lambda item: item.get("dependsOn") is not None):
        name = component["name"]
        outcome = {"source": component["repository"], "branch": branch(environment, component),
                   "release": component["release"], "namespace": component["namespace"]}
        records[name] = outcome
        try:
            if action == "build":
                if environment == "staging" and component.get("kind") == "connector":
                    record = previous.get(name, {})
                    if record.get("outcome") != "deployed":
                        raise SkipService("connector-not-deployed-in-dev")
                    image_artifacts(component, record, registry)
                    record = {k: record[k] for k in ("commit", "repository", "tag", "digest", "chartHash", "images", "overlayHashes") if k in record}
                    if previous[name].get("stagingChartHash"):
                        record["devChartHash"] = record["chartHash"]
                        record["chartHash"] = previous[name]["stagingChartHash"]
                        record["stagingBackupHash"] = previous[name]["stagingBackupHash"]
                    record.update(promotedFromDev=True, devHelmRevision=previous[name]["helmRevision"])
                else:
                    record = build_fn(component, environment, work / name, registry)
                outcome.update(record, outcome="built")
            else:
                dependency = component.get("dependsOn")
                if dependency and records.get(dependency, {}).get("outcome") != "deployed":
                    raise SkipService("dashboard-api-not-deployed")
                record = previous.get(name, {})
                if record.get("outcome") not in ("built", "deployed"):
                    raise SkipService("no-successful-build")
                if environment == "staging" and component.get("kind") == "connector":
                    if record.get("promotedFromDev") is not True or type(record.get("devHelmRevision")) is not int:
                        raise ServiceError("connector-not-promoted-from-dev")
                    outcome.update(promotedFromDev=True, devHelmRevision=record["devHelmRevision"])
                outcome.update({k: record[k] for k in ("commit", "repository", "tag", "digest", "chartHash", "images", "overlayHashes", "devChartHash", "stagingBackupHash") if k in record})
                outcome["helmRevision"] = deploy_fn(component, environment, record, work / name, registry)
                outcome["outcome"] = "deployed"
        except SkipService as error:
            outcome.update(getattr(error, "provenance", {}))
            outcome.update(outcome="skipped", reason=str(error))
        except ServiceError as error:
            outcome.update(error.provenance)
            outcome.update(outcome="failed", reason=str(error))
        except Exception:
            outcome.update(outcome="failed", reason="invalid-input-or-unexpected-tool-response")
        # Fixed, credential-free fields only. Never log exception/tool content.
        print(name + ": " + outcome["outcome"] + (" (" + outcome["reason"] + ")" if "reason" in outcome else ""))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "deploy"))
    parser.add_argument("--environment", choices=("dev", "staging"), required=True)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--acceptance", type=Path, help="Dev acceptance evidence required for staging")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "deploy" and args.environment == "staging":
        validate_cluster("staging", os.environ.get("KUBECONFIG_CREDENTIAL"),
                         json.loads(command(["kubectl", "config", "view", "--minify", "-o", "json"])))
    if not re.fullmatch(r"\d{12}\.dkr\.ecr\.ap-south-1\.amazonaws\.com", args.registry):
        parser.error("Expected ap-south-1 ECR registry")
    previous = json.loads(args.input.read_text(encoding="utf-8")) if args.input else {}
    if args.action == "deploy" or args.environment == "staging":
        expected = "dev" if args.action == "build" or args.environment == "dev" else "staging"
        if previous.get("environment") != expected or previous.get("configHash") != configuration_hash():
            parser.error("Release requires the matching build/deployment manifest")
    if args.environment == "staging":
        if not args.acceptance:
            parser.error("Staging requires reviewed dev acceptance evidence")
        acceptance = json.loads(args.acceptance.read_text(encoding="utf-8"))
        required = ("freshLogin", "aweStatistics", "aweTaskList", "authorizedApproval",
                    "wrongIssuerRejected", "odkAttachments", "duplicatePrevention",
                    "registryIntake", "odkApproval", "dashboardHealth", "dashboardReporting",
                    "stagingIdentityVerified")
        if acceptance.get("configHash") != previous.get("configHash") or any(acceptance.get(k) is not True for k in required):
            parser.error("Dev acceptance or staging configuration verification incomplete")
        connectors = {c["name"] for c in configuration() if c.get("kind") == "connector"}
        for name, record in previous.get("components", {}).items():
            if name in connectors and record.get("outcome") in ("built", "deployed"):
                expected_digests = {role: image["digest"] for role, image in record["images"].items()} if record.get("images") else record.get("digest")
                if acceptance.get("images", {}).get(name) != expected_digests:
                    parser.error("Acceptance does not cover every promoted digest")
                staging = acceptance.get("staging", {})
                if (staging.get("namespace") != environment_namespace("staging") or
                        not re.fullmatch(r"[0-9a-f]{64}", staging.get("connectorChartHash", "")) or
                        not re.fullmatch(r"[0-9a-f]{64}", staging.get("backupHash", ""))):
                    parser.error("Reviewed staging connector chart and final backup required")
                if args.action == "build":
                    record.update(stagingChartHash=staging["connectorChartHash"], stagingBackupHash=staging["backupHash"])
                elif record.get("chartHash") != staging["connectorChartHash"] or record.get("stagingBackupHash") != staging["backupHash"]:
                    parser.error("Staging connector rehearsal changed after promotion")
    with tempfile.TemporaryDirectory(prefix="registry-services-") as work:
        records = coordinate(configuration(environment=args.environment), args.action, args.environment, args.registry,
                             previous.get("components", {}), Path(work))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"environment": args.environment,
                                      "configHash": configuration_hash(),
                                      "components": records}, indent=2) + "\n", encoding="utf-8")
    return 2 if any(r["outcome"] == "failed" for r in records.values()) else 0


if __name__ == "__main__":
    # Lifecycle helpers import this module too; preserve the same error types
    # when the coordinator is launched directly as a script.
    sys.modules.setdefault("coordinator", sys.modules[__name__])
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, OSError, yaml.YAMLError):
        print("Invalid service configuration; private input withheld", file=sys.stderr)
        raise SystemExit(1)
