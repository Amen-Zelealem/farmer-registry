# Shared by ci/deploy/deploy-prod.sh and ci/deploy/rollback-prod.sh: the prod release, helm from a pinned image (the
# Jenkins controller has no helm) and the check that the bound kubeconfig points at prod and nothing else.
: "${KUBECONFIG:?bind the prod kubeconfig (Jenkins credential prod-farmer-kubeconfig)}"
export DELIVERY_ENVIRONMENT=prod HELM_NAMESPACE=farmer HELM_RELEASE=farmer-registry
HELM_IMAGE=${HELM_IMAGE:-alpine/helm:3.19.0}

helm() {
  docker run --rm --network host -u "$(id -u):$(id -g)" -e HOME=/tmp -e KUBECONFIG=/kubeconfig \
    -v "$KUBECONFIG:/kubeconfig:ro" -v "$PWD:$PWD" -w "$PWD" "$HELM_IMAGE" "$@"
}

check_cluster() {
  echo "== cluster"
  python3 - "$KUBECONFIG" "${KUBECONFIG_CREDENTIAL:-prod-farmer-kubeconfig}" <<'EOF'
import sys
import yaml
sys.path.insert(0, 'ci')
from environments import validate_cluster
with open(sys.argv[1], encoding='utf-8') as config:
    validate_cluster('prod', sys.argv[2], yaml.safe_load(config))
print('   kubeconfig points at prod only')
EOF
}
