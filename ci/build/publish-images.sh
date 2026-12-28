#!/usr/bin/env bash
# Push the registry images this build made (ci/build/images.sh) to ECR and record what was pushed. Run by the Publish
# stage of ci/pipelines/dev.groovy (develop) and the Publish images stage of ci/pipelines/main.groovy (prod), so both
# push the same images the same way. Needs AWS_REGION, ECR_REGISTRY, IMAGE_TAG, SOURCE_COMMIT, DELIVERY_ACTION and
# AWS credentials. Writes service-outcomes/registry-images.tsv (component, image, digest), which the chart packaging
# reads, and service-outcomes/publication.json.
set -euo pipefail
set +x
: "${ECR_REGISTRY:?}" "${IMAGE_TAG:?}" "${AWS_REGION:?}"
export DOCKER_CONFIG
DOCKER_CONFIG=$(mktemp -d)
trap 'rm -rf "$DOCKER_CONFIG"' EXIT
aws ecr get-login-password --region "$AWS_REGION" |
  docker login --username AWS --password-stdin "$ECR_REGISTRY"
mkdir -p service-outcomes
: > service-outcomes/registry-images.tsv
# The registry images only. The connector images (registry-connector-api, registry-connector-ui) have
# one builder, ci/services/coordinator.py, which pushes them with this build's tag; a second push of
# the same tag is refused by the immutable repository (test_publish_and_coordinator_never_share_a_repository).
for component in staff-api partner-api celery db-seed sanity-tests staff-ui; do
  repository=$(python3 ci/deploy/image_names.py repository "$component")
  image="$ECR_REGISTRY/$repository:$IMAGE_TAG"
  # A new platform version is a new repository name, and ECR does not create repositories on push:
  # a missing one gets the standard settings (immutable tags, scan on push, AES256, owner and
  # naming tags) and the lifecycle policy of the image's repository before eoan. Tags are
  # immutable, so a version is pushed once: a taken one fails here.
  python3 ci/build/ecr_repository.py ensure "$repository" \
    "$(python3 ci/deploy/image_names.py legacy "$component")"
  docker tag "oan-ci/$component:$IMAGE_TAG" "$image"
  docker push "$image"
  digest=$(aws ecr describe-images --region "$AWS_REGION" --repository-name "$repository" \
    --image-ids "imageTag=$IMAGE_TAG" --query 'imageDetails[0].imageDigest' --output text)
  printf '%s\t%s\t%s\n' "$component" "$image" "$digest" >> service-outcomes/registry-images.tsv
done
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -e DELIVERY_ACTION \
  -e ECR_REGISTRY -e IMAGE_TAG -e SOURCE_COMMIT \
  -v "$PWD:/repo" "oan-ci/validation:$IMAGE_TAG" \
  python ci/delivery.py publication service-outcomes/publication.json
