#!/usr/bin/env bash
# Roll prod (ATI's oan-cluster, release farmer-registry in namespace farmer) back to the revision that was deployed
# before the current one. Run by the operator action prod-rollback (ci/pipelines/prod.groovy) on the Jenkins
# controller, or by hand from any host ATI allows:
#
#   KUBECONFIG=<prod kubeconfig> ci/deploy/rollback-prod.sh
#
# Failed revisions are skipped: the target is the newest earlier revision that once ran (status superseded). A rollback
# restores the chart, images and values of that revision, not the database: changes made by the startup migrations and
# the db-seed hook stay. Restore data from a backup if a migration has to be undone.
set -euo pipefail
source ci/deploy/prod-common.sh

check_cluster

echo "== history"
history=$(helm history "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json)
target=$(printf '%s' "$history" | python3 -c '
import json, sys
revisions = sorted(json.load(sys.stdin), key=lambda r: r["revision"])
current = [r for r in revisions if r["status"] == "deployed"]
if len(current) != 1:
    sys.exit("STOP: expected exactly one deployed revision")
earlier = [r for r in revisions if r["revision"] < current[0]["revision"] and r["status"] == "superseded"]
if not earlier:
    sys.exit("STOP: no earlier revision to roll back to")
print(earlier[-1]["revision"])
')
helm history "$HELM_RELEASE" -n "$HELM_NAMESPACE" --max 5

echo "== rollback to revision $target"
helm rollback "$HELM_RELEASE" "$target" -n "$HELM_NAMESPACE" --wait --timeout 30m
helm history "$HELM_RELEASE" -n "$HELM_NAMESPACE" --max 2
