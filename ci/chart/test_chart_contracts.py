"""Render this repository's registry chart templates on their own, without the platform subchart."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parents[2] / "helm" / "openg2p-farmer-registry"
HELM = os.environ.get("HELM", "helm")


def values():
    return yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))


def render(templates, data, *args):
    """Helm output for the named templates of the chart, rendered with `data` as values."""
    with tempfile.TemporaryDirectory() as directory:
        fixture = Path(directory)
        (fixture / "templates").mkdir()
        for name in templates:
            shutil.copyfile(CHART / "templates" / name, fixture / "templates" / name)
        (fixture / "Chart.yaml").write_text("apiVersion: v2\nname: contract\nversion: 1.0.0+test\n")
        (fixture / "values.yaml").write_text(yaml.safe_dump(data))
        return subprocess.run([HELM, "template", "owned", str(fixture), *args], check=False,
                              capture_output=True, text=True, encoding="utf-8")


class ChartContracts(unittest.TestCase):
    def documents(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return [document for document in yaml.safe_load_all(result.stdout) if document]

    def test_the_celery_worker_replaces_its_database_connections_at_every_use(self):
        # Its task modules run on separate event loops and share the pool.
        environment = values()["registry"]["celeryWorker"]["envVars"]
        self.assertEqual(environment["REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE"], "0")

    def test_a_failed_startup_migration_fails_the_pod_and_the_init_waits_for_the_grant(self):
        command = [HELM, "template", "oan-check", str(CHART), "--namespace", "oan-check"]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        for component, module, prefix, env in (
            ("staff-portal-api", "openg2p_registry_staff_api", "STAFF_PORTAL", "REGISTRY_STAFF_PORTAL_API"),
            ("partner-api", "openg2p_registry_partner_api", "PARTNER", "REGISTRY_PARTNER_API"),
        ):
            with self.subTest(component=component):
                deployment, = [
                    doc for doc in self.documents(result)
                    if doc["kind"] == "Deployment"
                    and doc["spec"]["selector"]["matchLabels"].get("app.kubernetes.io/component") == component
                ]
                pod = deployment["spec"]["template"]["spec"]
                container = pod["containers"][0]
                self.assertEqual(container["command"], ["sh", "-c"])
                start, = container["args"]
                self.assertTrue(start.startswith(f"python3 -m {module}.main migrate && exec "), start)
                self.assertNotIn(";", start)
                init, = [item for item in pod["initContainers"] if item["name"] == "postgres-checker"]
                wait = init["args"][1]
                self.assertIn("has_schema_privilege(current_user,'public','CREATE')", wait)
                self.assertIn(f'PGPASSWORD="${{{env}_DB_PASSWORD}}"', wait)
                self.assertNotIn("pg_isready", wait)
                names = {entry["name"] for entry in init["env"]}
                self.assertLessEqual({f"{env}_DB_{key}" for key in ("HOSTNAME", "USERNAME", "PASSWORD", "DBNAME")}, names)
                self.assertTrue(all("value" not in entry for entry in init["env"] if entry["name"].endswith("_DB_PASSWORD")))

    def test_odk_geo_sync_is_off_by_default_and_reads_its_password_from_a_secret(self):
        data = values()
        self.assertFalse(data["odkGeoSync"]["enabled"])
        self.assertFalse(data["odkGeoSync"]["runOnInstall"])
        data["odkGeoSync"].update(
            enabled=True, runOnInstall=True,
            image={"repository": "example.invalid/odk-geo-sync", "tag": "source-123", "digest": ""},
            odk={"url": "https://central.example.invalid", "projectId": "5",
                 "credentialsSecret": {"name": "registry-central", "emailKey": "email", "passwordKey": "password"}})
        documents = self.documents(render(("odk-geo-sync.yaml", "_oan.tpl"), data))
        self.assertEqual({document["kind"] for document in documents}, {"CronJob", "Job"})
        cron = next(document for document in documents if document["kind"] == "CronJob")
        self.assertEqual(cron["spec"]["concurrencyPolicy"], "Forbid")
        container = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
        env = {item["name"]: item for item in container["env"]}
        self.assertEqual(env["ODK_CENTRAL_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"], "registry-central")
        self.assertNotIn("value", env["ODK_CENTRAL_PASSWORD"])
        self.assertEqual(env["ODK_PROJECT_ID"]["value"], "5")

    def test_staff_access_job_is_opt_in_and_refuses_an_incomplete_setup(self):
        data = {"registry": {"dbSeed": {"image": {"repository": "example.invalid/seed", "tag": "fixture"}}},
                "staffAccess": dict(values()["staffAccess"], enabled=False, existingSecret="fixture-secret", policyKeys=["fixture-policy"])}
        template = ("staff-access-job.yaml",)
        self.assertEqual(self.documents(render(template, data)), [])
        data["staffAccess"]["enabled"] = True
        job = self.documents(render(template, data))[0]
        container = job["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["command"], ["python3", "/seed/staff_access.py"])
        self.assertEqual(container["envFrom"][0]["secretRef"]["name"], "fixture-secret")
        self.assertFalse(job["spec"]["template"]["spec"]["automountServiceAccountToken"])
        self.assertEqual({item["name"]: item["value"] for item in container["env"]}["STAFF_SEED_REGISTRY"], "farmer")
        for broken in ({"existingSecret": ""}, {"policyKeys": []}):
            self.assertNotEqual(render(template, dict(data, staffAccess=dict(data["staffAccess"], **broken))).returncode, 0)

    def test_registrant_auth_hook_writes_the_acr_values_and_defaults_to_the_pin(self):
        template = (CHART / "templates" / "registrant-auth.yaml").read_text(encoding="utf-8")
        self.assertIn("toJson $v.acrValues", template)
        self.assertIn("acr_values = EXCLUDED.acr_values", template)
        self.assertEqual(values()["registrantAuth"]["acrValues"], ["mosip:idp:acr:static-code"])

    def test_one_reporting_hook_keeps_database_and_master_data_credentials_apart(self):
        data = values()
        data["analytics"]["bulkSample"]["enabled"] = False
        data["analytics"]["dashboards"]["enabled"] = False
        data["registry"]["dbSeed"]["image"] = {"repository": "example.invalid/oan-seed", "tag": "verified-source"}
        documents = self.documents(render(("reporting-views.yaml", "analytics-jobs.yaml", "_mds-api-env.tpl"), data))
        self.assertEqual(len(documents), 1, "Reporting creation must have one owning hook")
        job = documents[0]
        self.assertEqual(job["metadata"]["annotations"]["helm.sh/hook"], "post-install,post-upgrade")
        container = job["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["image"], "example.invalid/oan-seed:verified-source")
        self.assertIn("sync_geo_levels.py", container["command"][-1])
        env = {item["name"]: item for item in container["env"]}
        self.assertNotIn("value", env["MDS_CLIENT_SECRET"])
        self.assertNotIn("value", env["PGPASSWORD"])
        self.assertNotEqual(env["MDS_CLIENT_SECRET"]["valueFrom"]["secretKeyRef"],
                            env["PGPASSWORD"]["valueFrom"]["secretKeyRef"])


if __name__ == "__main__":
    unittest.main()
