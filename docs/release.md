# Release

How a Farmer Registry version is numbered, built and promoted. Where each version goes is in
[deployment](deployment.md).

## Versions

| What | Where it is set | Example |
| --- | --- | --- |
| Repository version | `version` in [`init.yaml`](../init.yaml) | `1.0.1` |
| Build version: image tag and chart version | `<version>-<branch>.<BUILD_NUMBER>`; a build of `main` has `rc` in place of the branch ([`ci/deploy/image_names.py`](../ci/deploy/image_names.py)) | `1.0.1-develop.57` |
| Staging version | the rc of a develop build, added by the staging promotion | |
| OpenG2P platform (`rpVersion`) | `ARG BASE_IMAGE_VERSION` in `docker/*/Dockerfile`, `Chart.yaml`, `Chart.lock` and the native contract | `1.2.2-rc.625` |
| Farmer extension package | `__version__` in `farmer-extension/src/openg2p_registry_farmer_extension/__init__.py` | `1.0.3+oan.1` |

The six platform images carry `-<rpVersion>` in their repository name, so a platform bump starts new ECR repositories:
`eoan/farmer-registry/staff-api-1.2.2-rc.625:1.0.1-develop.57`. ECR tags are immutable, and deployments pin images by
digest. The naming follows oan-helm `docs/release/naming-standard.md`, section 6.

`helm/openg2p-farmer-registry/Chart.yaml` keeps `version: 0.0.0`. The build writes the real version into the archive
it packages.

## Release flow

The [promote button](deployment.md#promote-button) raises the patch number in [`init.yaml`](../init.yaml) on `develop`
after each promotion to `staging`, so no two promotions have the same version. Builds in between differ by their build
number. To raise the minor or major number, change `version` by a small pull request to `develop`; the promoted commit
keeps that number, and the button raises the patch number after it.

1. **Merge to `develop`.** The build validates, publishes the images and deploys them to dev. It then publishes the
   packaged chart to oan-helm `repository/develop/`, where oan-helm's workflow updates the index, changelog and
   rollback history. See [dev delivery](dev-farmer-first.md#chart-packaging-and-publication).
2. **Promote `develop` to `staging`** with the [promote button](deployment.md#promote-button). The staging build promotes the chart develop built from the same tree. It adds
   the rc tag to the same image digests, deploys to staging and publishes the rc chart. Nothing is rebuilt. See
   [merge through develop and staging](operations/merge-develop-staging.md).
3. **Promote `staging` to `main`** with the same button, after the release has been approved: this installs on ATI
   production. The main build validates, builds and publishes the images from `main`'s tree,
   packages `<version>-rc.<n>`, dry-runs and deploys it to prod, then publishes it to oan-helm `repository/main/`.
   The images are built again from the tree staging ran, not re-tagged. The operator actions `prod-dry-run` and
   `prod-deploy` stay for the chart pinned in `ci/deploy/oan-chart-prod.json`. See [deployment](deployment.md#production).

Before step 2, add the changes to [CHANGELOG.md](../CHANGELOG.md) under a heading for the version being promoted.

## Changing the platform version

Run `scripts/bump-rp-version.sh <version>`. It writes the six Dockerfiles, `Chart.yaml`, `Chart.lock` and the native
contract together, and these tests fail when the copies disagree:

- `test/unit/test_base_image_pin_lockstep.py`;
- `ci/build/check_rp_commit.py`, which checks the staff UI's platform commit;
- `test/unit/test_metadata_consistency.py`, which checks the platform's base model columns.

A platform bump also needs a fresh hosted acceptance run. See the
[native release contract](native-release-contract.md).

## Rollback

What the pipelines do today:

- Dev: the deploy is `--atomic`, so a failed upgrade puts the previous Helm revision back.
- A Helm rollback restores the chart and values, not data that hooks or users wrote.
- Data is restored only from a backup. See [rollback and recovery](deployment.md#rollback-and-recovery).

The rollback policy is still to be agreed: when a release is rolled back instead of fixed forward, who decides, and
how a database change is undone.
