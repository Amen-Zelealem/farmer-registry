#!/usr/bin/env bash
# Shared upgrade of the OAN chart (built by this develop build, or the pinned one) for explicit environment/namespace pairs (dev/farmer and
# staging/farmer). No schema writes.
set -euo pipefail
set +x
umask 077
: "${KUBECONFIG:?Jenkins must bind farmer-dev-kubeconfig}"
: "${ECR_REGISTRY:?Missing published ECR registry}"
: "${IMAGE_TAG:?Missing immutable commit image tag}"
DELIVERY_ENVIRONMENT=${DELIVERY_ENVIRONMENT:-dev}
export DELIVERY_ENVIRONMENT
case "$DELIVERY_ENVIRONMENT:${HELM_NAMESPACE:-}" in
  dev:farmer) ;;
  staging:farmer) : "${STAGING_EVIDENCE_FILE:?Bind trusted staging rehearsal evidence}" ;;
  *) echo 'Invalid deployment environment/namespace pair' >&2; exit 1 ;;
esac
test "${HELM_RELEASE:-}" = farmer-registry
STATE=$(mktemp -d)
cleanup() {
  rm -rf "$STATE"
}
trap cleanup EXIT

# A develop build installs the chart it packaged (built-chart/ of ci/deploy/package_chart.py), with that chart's pin.
if [[ -n "${BUILT_CHART_DIR:-}" ]]; then
  test "${DELIVERY_ENVIRONMENT:-dev}" = dev
  cp "$BUILT_CHART_DIR/pin.json" "$STATE/built-chart-pin.json"
  export OAN_BUILT_CHART_PIN="$STATE/built-chart-pin.json"
fi

# Python dependencies live in Docker on both agents; host Helm/kubectl keep the
# existing VPN access. The helper receives no kubeconfig or Docker socket.
guard() {
  # Bash 4.3 + nounset cannot expand an empty array. Keep this nonempty.
  local evidence_args=(-e APPLY_COMMONS_IDENTITY -e DELIVERY_ENVIRONMENT -e KUBECONFIG_CREDENTIAL -e HELM_NAMESPACE -e HELM_RELEASE)
  if [[ "$DELIVERY_ENVIRONMENT" == staging ]]; then
    evidence_args+=(-v "$STAGING_EVIDENCE_FILE:/staging-evidence.json:ro" -e STAGING_EVIDENCE_FILE=/staging-evidence.json)
  fi
  if [[ "${APPLY_COMMONS_IDENTITY:-false}" == true ]]; then
    : "${IDENTITY_EVIDENCE_FILE:?Bind fresh identity readiness evidence}"
    evidence_args+=(-v "$IDENTITY_EVIDENCE_FILE:/identity-evidence.json:ro" -e IDENTITY_EVIDENCE_FILE=/identity-evidence.json)
  fi
  docker run --rm --network none --user "$(id -u):$(id -g)" \
    -e OAN_VALUES_FILE -e ECR_REGISTRY -e IMAGE_TAG -e SOURCE_COMMIT -e OAN_CHART_ARCHIVE -e OAN_BUILT_CHART_PIN "${evidence_args[@]}" \
    -v "$PWD:/repo:ro" -v "$STATE:$STATE" \
    "oan-ci/validation:$IMAGE_TAG" python "${GUARD_SCRIPT:-ci/deploy/deployment.py}" "$@"
}

# Dev and staging each deploy only the OAN chart pinned for them.
GUARD_SCRIPT=ci/deploy/oan_chart.py guard require-deployable "$DELIVERY_ENVIRONMENT"
if [[ "$DELIVERY_ENVIRONMENT" == staging ]]; then
  # Never install a chart older than the one staging runs (staging follows promotions, which install rc charts).
  if ! helm get metadata "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$STATE/running-chart.json" 2> "$STATE/metadata.err"; then
    grep -q 'not found' "$STATE/metadata.err" || { cat "$STATE/metadata.err" >&2; exit 1; }
    : > "$STATE/running-chart.json"
  fi
  GUARD_SCRIPT=ci/deploy/oan_chart.py guard require-current staging "$STATE/running-chart.json"
fi

if [[ "$DELIVERY_ENVIRONMENT" == staging ]]; then
  kubectl config view --minify -o json > "$STATE/cluster.json"
  GUARD_SCRIPT=ci/deploy/staging.py guard cluster "$STATE/cluster.json"
fi

# Reading an existing release is mandatory; never install placeholder defaults
# after a credential, namespace or context mistake. Private manifests stay local.
if [[ -n "${REGISTRY_OUTCOME_FILE:-}" ]]; then
  guard provenance
  guard attempt "$STATE/attempt.json"
  mkdir -p "$(dirname "$REGISTRY_OUTCOME_FILE")"
  cp "$STATE/attempt.json" "$REGISTRY_OUTCOME_FILE"
fi
helm status "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$STATE/status.json"
guard status "$STATE/status.json"
MODE=$(guard upgrade-mode "$STATE/status.json")
UPGRADE_FLAGS=(--reset-values --wait --wait-for-jobs --timeout 20m)
if [[ "$MODE" == normal && "$DELIVERY_ENVIRONMENT" == dev ]]; then
  UPGRADE_FLAGS+=(--atomic)
elif [[ "$MODE" != normal ]]; then
  echo 'Recovering a failed release with all preflight gates. Automatic rollback is disabled to avoid restoring an older successful revision.'
else
  echo 'Staging promotion keeps automatic Helm rollback disabled across schema migrations.'
fi
helm get manifest "$HELM_RELEASE" -n "$HELM_NAMESPACE" > "$STATE/before.yaml"
# Helm stores hook ConfigMaps separately. Include their existing identities
# rather than treating them as unreviewed new persistent resources.
printf '\n---\n' >> "$STATE/before.yaml"
helm get hooks "$HELM_RELEASE" -n "$HELM_NAMESPACE" >> "$STATE/before.yaml"
if [[ "$DELIVERY_ENVIRONMENT" == staging ]]; then
  helm get values "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$STATE/values.json"
  GUARD_SCRIPT=ci/deploy/staging.py guard cutover "$STATE/status.json" "$STATE/values.json" "$STATE/before.yaml"
  ENVIRONMENT_VALUES="$STATE/values.json"
else
  ENVIRONMENT_VALUES="$STATE/environment-values.yaml"
  source ci/deploy/dev-values.sh
  fetch_dev_values "$ENVIRONMENT_VALUES"
fi
CHART="$STATE/oan-farmer.tgz"
if [[ -n "${BUILT_CHART_DIR:-}" ]]; then
  cp "$BUILT_CHART_DIR"/*.tgz "$CHART"
else
  URL=$(GUARD_SCRIPT=ci/deploy/oan_chart.py guard url)
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 \
    --output "$CHART" "$URL"
fi
GUARD_SCRIPT=ci/deploy/oan_chart.py guard verify "$CHART"
export OAN_CHART_ARCHIVE="$CHART"
guard prepare "$ENVIRONMENT_VALUES" "$STATE/before.yaml" "$STATE/values.yaml"

# This gate includes all 36 intake/register/history coordinate columns and the
# document-history field. Migrations remain explicit backed-up operator actions.
check_schema() {
  kubectl exec -i -n "$HELM_NAMESPACE" deploy/farmer-registry-staff-portal-api -c staff-portal-api -- \
    python3 - < scripts/operations/commons/check_geo_schema.py
}
check_schema
helm lint "$CHART" --strict -f "$STATE/values.yaml" > "$STATE/lint.log"
RENDER_FLAGS=(--is-upgrade --dry-run=server)
export OAN_VALUES_FILE="$STATE/values.yaml" OAN_CHART_ONLY=false
RENDER_FLAGS+=(--post-renderer ci/deploy/oan-renderer.sh)
UPGRADE_FLAGS+=(--post-renderer ci/deploy/oan-renderer.sh)
helm template "$HELM_RELEASE" "$CHART" -n "$HELM_NAMESPACE" \
  -f "$STATE/values.yaml" "${RENDER_FLAGS[@]}" > "$STATE/after.yaml"
guard validate "$STATE/before.yaml" "$STATE/after.yaml"

# Another operator may have changed the release while images/chart were checked.
helm status "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$STATE/current-status.json"
guard unchanged "$STATE/status.json" "$STATE/current-status.json"

# The chart's secret lookups run against the cluster during upgrade. Do not
# kubectl-apply the offline template: its generated Secret values are previews.
if ! helm upgrade "$HELM_RELEASE" "$CHART" -n "$HELM_NAMESPACE" \
  -f "$STATE/values.yaml" "${UPGRADE_FLAGS[@]}" \
  > "$STATE/upgrade.log" 2>&1; then
  echo "Registry Helm upgrade failed (mode: $MODE). Inspect Helm history and seed/sanity pod logs with the deployment credentials." >&2
  if [[ "$MODE" == normal && "$DELIVERY_ENVIRONMENT" == dev ]]; then
    echo 'The atomic upgrade has put the previous revision back (see the newest "rollback" row in the history below). A rollback restores the chart and values; it does not undo what hooks wrote to a database.' >&2
  fi
  guard diagnose "$STATE/upgrade.log" || echo 'Could not classify the private Helm error log.' >&2
  # Print status only; manifests and raw seed logs may contain credentials/data.
  helm history "$HELM_RELEASE" -n "$HELM_NAMESPACE" --max 3 || true
  kubectl get jobs,pods -n "$HELM_NAMESPACE" || true
  exit 1
fi
helm status "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$STATE/final-status.json"
guard complete "$STATE/final-status.json"
for component in staff-portal-api partner-api staff-portal-ui celery-worker celery-beat-producer; do
  kubectl rollout status "deployment/$HELM_RELEASE-$component" -n "$HELM_NAMESPACE" --timeout=180s
done
helm get manifest "$HELM_RELEASE" -n "$HELM_NAMESPACE" > "$STATE/deployed.yaml"
printf '\n---\n' >> "$STATE/deployed.yaml"
helm get hooks "$HELM_RELEASE" -n "$HELM_NAMESPACE" >> "$STATE/deployed.yaml"
guard validate "$STATE/before.yaml" "$STATE/deployed.yaml"
check_schema
# The seed applies metadata with ON_ERROR_STOP=0; fail the delivery if OAN's checks do not hold.
CHECKS=ci/validation/seed_checks/90_checks.sql
python3 scripts/operations/commons/check_seed_metadata.py "$CHECKS" > "$STATE/check_seed_metadata.py"
kubectl exec -i -n "$HELM_NAMESPACE" deploy/farmer-registry-staff-portal-api -c staff-portal-api -- python3 - < "$STATE/check_seed_metadata.py"

# The partner API's DCI response-signing public key (chart dciSigning hook), for
# the consuming registries' chart values; the private key never leaves the Secret.
if kubectl get configmap "$HELM_RELEASE-dci-signing-public" -n "$HELM_NAMESPACE" > /dev/null 2>&1; then
  echo "DCI response-signing public key (kid $(kubectl get configmap "$HELM_RELEASE-dci-signing-public" -n "$HELM_NAMESPACE" -o go-template='{{index .data "kid"}}')):"
  kubectl get configmap "$HELM_RELEASE-dci-signing-public" -n "$HELM_NAMESPACE" -o go-template='{{index .data "public-key.pem"}}'
  echo
fi
if [[ -n "${REGISTRY_OUTCOME_FILE:-}" ]]; then
  guard outcome "$STATE/final-status.json" "$STATE/outcome.json"
  mkdir -p "$(dirname "$REGISTRY_OUTCOME_FILE")"
  cp "$STATE/outcome.json" "$REGISTRY_OUTCOME_FILE"
fi
echo "Deployed Registry to $HELM_NAMESPACE; shared and optional releases are coordinated separately."
