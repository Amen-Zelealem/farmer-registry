#!/usr/bin/env bash
# Apply the declared Farmer connector definitions (helm/environments/<env>/farmer-connector-definitions.yaml)
# with the farmer-connector-definitions release. Runs after the services deploy, on the deploy agent, with the
# environment's kubeconfig in KUBECONFIG. The hook Job runs the image of the running connector API, so a paused
# connector (no API replicas) is skipped: there is nothing to apply the rows to. On prod (ATI's oan-cluster, after
# ci/deploy/connector-prod.sh) helm and kubectl come from the pinned images of ci/deploy/prod-common.sh.
#
#   bash ci/deploy/connector-definitions.sh dev|staging|prod
set -euo pipefail
environment=${1:?Expected dev, staging or prod}
case "$environment" in dev|staging|prod) ;; *) echo "Unknown environment: $environment" >&2; exit 2 ;; esac
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
if [[ "$environment" == prod ]]; then
  source ci/deploy/prod-common.sh
  check_cluster
fi
namespace=farmer
values="helm/environments/$environment/farmer-connector-definitions.yaml"
test -f "$values"

replicas=$(kubectl -n "$namespace" get deployment farmer-registry-connector-api -o jsonpath='{.status.readyReplicas}')
if [[ -z "$replicas" || "$replicas" == 0 ]]; then
  echo "[connector-definitions] SKIPPED: farmer-registry-connector-api has no ready replica"
  exit 0
fi
image=$(kubectl -n "$namespace" get deployment farmer-registry-connector-api -o jsonpath='{.spec.template.spec.containers[0].image}')
test -n "$image"
# Pull that image with the API's own pull secrets. On staging the chart default (ecr-pull-secret) is not
# refreshed; the API also has the release's refreshed farmer-registry-ecr-pull-secret.
pull_args=()
index=0
for secret in $(kubectl -n "$namespace" get deployment farmer-registry-connector-api \
    -o jsonpath='{range .spec.template.spec.imagePullSecrets[*]}{.name}{" "}{end}'); do
  pull_args+=(--set-string "imagePullSecrets[$index].name=$secret")
  index=$((index + 1))
done

helm upgrade --install farmer-connector-definitions helm/farmer-connector-definitions -n "$namespace" \
  -f "$values" --set-string "image=$image" "${pull_args[@]}" --atomic --wait --timeout 20m
echo "[connector-definitions] applied $values with $image"
