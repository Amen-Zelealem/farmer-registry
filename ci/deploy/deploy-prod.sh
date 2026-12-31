#!/usr/bin/env bash
# Deploy the pinned chart (ci/deploy/oan-chart-prod.json) to prod: ATI's oan-cluster, release farmer-registry in
# namespace farmer. Run by ci/pipelines/prod.groovy on the Jenkins controller, the only Jenkins host whose address ATI
# allows, or by hand from any allowed host:
#
#   KUBECONFIG=<prod kubeconfig> ci/deploy/deploy-prod.sh            # upgrade
#   KUBECONFIG=<prod kubeconfig> DRY_RUN=1 ci/deploy/deploy-prod.sh  # server dry run, nothing applied
#   BUILT_CHART_DIR=built-chart ...                                  # the chart a main build packaged, not the pin
#
# Values, in order: oan-helm's environments/ati at the pinned commit (the domain, the release's web addresses, its own
# values), each checked against its sha256, then this repository's prod layers. The release must already exist and is
# never moved to an older chart. Helm runs from a pinned image (the controller has no helm); --atomic rolls a failed
# upgrade back, which restores images only: database changes made by the db-seed hook stay.
set -euo pipefail
source ci/deploy/prod-common.sh
work=$(mktemp -d "$PWD/.prod-deploy.XXXXXX")
trap 'rm -rf "$work"' EXIT

fetch() {  # fetch <url> <sha256> <path>
  curl -fsSL --retry 3 -o "$3" "$1"
  [ "$(sha256sum "$3" | cut -d' ' -f1)" = "$2" ] || { echo "STOP: $1 does not match its pinned sha256" >&2; exit 1; }
}

check_cluster

echo "== chart"
pin=ci/deploy/oan-chart-prod.json
if [ -n "${BUILT_CHART_DIR:-}" ]; then
  # A main build (ci/pipelines/main.groovy) deploys the chart it packaged: its pin.json replaces the chart part of the
  # committed pin for every oan_chart.py call below (ci/deploy/oan_chart.py profile); the ATI values stay pinned.
  export OAN_BUILT_CHART_PIN="$BUILT_CHART_DIR/pin.json"
  archives=("$BUILT_CHART_DIR"/openg2p-farmer-registry-*.tgz)
  [ "${#archives[@]}" = 1 ] && [ -f "${archives[0]}" ] ||
    { echo "STOP: $BUILT_CHART_DIR must hold exactly one openg2p-farmer-registry archive" >&2; exit 1; }
  python3 ci/deploy/oan_chart.py require-deployable prod > /dev/null
  version=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['version'])" "$OAN_BUILT_CHART_PIN")
  chart="$work/openg2p-farmer-registry-$version.tgz"
  cp "${archives[0]}" "$chart"
else
  python3 ci/deploy/oan_chart.py require-deployable prod > /dev/null
  version=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['version'])" "$pin")
  digest=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['sha256'])" "$pin")
  chart="$work/openg2p-farmer-registry-$version.tgz"
  fetch "$(python3 ci/deploy/oan_chart.py url)" "$digest" "$chart"
fi
python3 ci/deploy/oan_chart.py verify "$chart"

echo "== values"
mkdir -p "$work/values" "$work/install"
flags=()
n=0
while read -r url sha; do
  n=$((n + 1))
  file="$work/values/$n-$(basename "$url")"
  fetch "$url" "$sha" "$file"
  flags+=(-f "$file")
  echo "   $url"
done < <(python3 ci/deploy/oan_chart.py values-files prod)
for layer in farmer-location farmer-dci-signing farmer-identity farmer-outgestion farmer-capacity; do
  flags+=(-f "helm/environments/prod/$layer.yaml")
  echo "   helm/environments/prod/$layer.yaml"
done

echo "== running release"
helm status "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$work/status.json"
helm get values "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o yaml > "$work/running-values.yaml"
python3 ci/environments.py prod --status "$work/status.json" --values "$work/running-values.yaml"
helm get metadata "$HELM_RELEASE" -n "$HELM_NAMESPACE" -o json > "$work/metadata.json"
python3 ci/deploy/oan_chart.py require-current prod "$work/metadata.json"

echo "== hosts"
# oan-helm's own check, from the same commit as the values: every web address must be <name>-oan.<baseDomain>.
commit=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['values']['commit'])" "$pin")
curl -fsSL --retry 3 -o "$work/install/hosts-check.sh" \
  "https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/oan-helm/$commit/environments/ati/install/hosts-check.sh"
cp "$work/values/1-domain.yaml" "$work/values/domain.yaml"
helm template "$HELM_RELEASE" "$chart" -n "$HELM_NAMESPACE" "${flags[@]}" | sh "$work/install/hosts-check.sh"

if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "== dry run (nothing applied)"
  helm upgrade "$HELM_RELEASE" "$chart" -n "$HELM_NAMESPACE" "${flags[@]}" --dry-run=server --hide-secret \
    | awk '/^kind: /{k=$2} /^  name: /{if(k){print k, $2; k=""}}' | sort | uniq -c | sort -k2
  exit 0
fi

echo "== upgrade to openg2p-farmer-registry $version"
helm upgrade "$HELM_RELEASE" "$chart" -n "$HELM_NAMESPACE" "${flags[@]}" --atomic --wait --timeout 30m
helm history "$HELM_RELEASE" -n "$HELM_NAMESPACE" --max 2
kubectl -n "$HELM_NAMESPACE" logs job/farmer-registry-sanity --tail=3 2>/dev/null || echo "   (no sanity job log)"
