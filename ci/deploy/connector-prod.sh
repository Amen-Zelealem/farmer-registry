#!/usr/bin/env bash
# Install or upgrade the prod Farmer connector (releases farmer-connector-credentials and farmer-registry-connector, ATI's
# oan-cluster, namespace farmer) after a main build's registry deploy, the way connector-staging.sh follows a staging
# promotion. What runs is oan-helm main's environments/ati/install/farmer-connector.sh with its charts
# (addons/farmer-connector, addons/farmer-connector-credentials) and values (environments/ati/values/farmer-connector*.yaml).
# The connector images are pinned in those values: the main build does not build connector images. The connector
# definitions (which ODK server and form) follow: ci/deploy/connector-definitions.sh prod.
#
# Run by ci/pipelines/main.groovy on the controller (label ati-prod-deploy) with the prod kubeconfig in KUBECONFIG. Helm and
# kubectl run from the pinned images of prod-common.sh; the oan-helm script gets them as wrapper commands.
#
#   KUBECONFIG=<prod kubeconfig> bash ci/deploy/connector-prod.sh            # install or upgrade
#   KUBECONFIG=<prod kubeconfig> DRY_RUN=1 bash ci/deploy/connector-prod.sh  # server dry run, nothing applied
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source ci/deploy/prod-common.sh
work=$(mktemp -d "$PWD/.connector-prod.XXXXXX")
trap 'rm -rf "$work"' EXIT

check_cluster

echo "== oan-helm"
git clone --quiet --depth 1 --filter=blob:none --sparse \
  https://github.com/Centre-for-Open-Societal-Systems/oan-helm.git "$work/oan-helm"
git -C "$work/oan-helm" sparse-checkout set environments/ati/install environments/ati/values \
  addons/farmer-connector addons/farmer-connector-credentials
echo "   main $(git -C "$work/oan-helm" rev-parse --short=12 HEAD)"

# The pinned images as commands; the workspace is mounted at its own path so the script's relative paths resolve.
mkdir "$work/bin"
cat > "$work/bin/helm" <<EOF
#!/bin/sh
exec docker run --rm --network host -u "$(id -u):$(id -g)" -e HOME=/tmp -e KUBECONFIG=/kubeconfig \\
  -v "$KUBECONFIG:/kubeconfig:ro" -v "$PWD:$PWD" -w "\$PWD" "$HELM_IMAGE" "\$@"
EOF
cat > "$work/bin/kubectl" <<EOF
#!/bin/sh
exec docker run --rm --network host -u "$(id -u):$(id -g)" -e HOME=/tmp -e KUBECONFIG=/kubeconfig \\
  -v "$KUBECONFIG:/kubeconfig:ro" "$KUBECTL_IMAGE" kubectl "\$@"
EOF
chmod +x "$work/bin/helm" "$work/bin/kubectl"
if command -v kubectl > /dev/null 2>&1; then rm "$work/bin/kubectl"; ln -s "$(command -v kubectl)" "$work/bin/kubectl"; fi

echo "== connector"
HELM="$work/bin/helm" KUBECTL="$work/bin/kubectl" DRY="${DRY_RUN:-0}" \
  sh "$work/oan-helm/environments/ati/install/farmer-connector.sh"
