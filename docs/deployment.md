# Deployment

How the Farmer Registry reaches each environment, and where the detailed procedures are. Each change goes through
Jenkins. Never run `helm` or `psql` against an environment by hand.

## What is deployed

One Helm release, `farmer-registry`: the chart `helm/openg2p-farmer-registry`, which wraps the OpenG2P `openg2p-registry`
chart at the platform version pinned by `ARG BASE_IMAGE_VERSION` in `docker/*/Dockerfile`. It runs six images built here:
staff-ui, staff-api, partner-api, celery (worker and beat), db-seed and sanity-tests. Their names follow
[`ci/deploy/image_names.py`](../ci/deploy/image_names.py).

These are separate releases with their own delivery: the connector, the dashboards, Crop, Livestock and the shared
Commons services. See [service coordination](operations/coordinated-services-rollout.md) and
[dashboard delivery](dashboard-delivery.md).

On install and on every upgrade, the post-install hooks replay the seed (`meta_data/`, `awe_meta_data/`) and run the
sanity smoke tests. The seed is idempotent (`test/unit/test_seed_on_conflict.py`). The hooks do not check the forms: the
`ci/deploy` scripts run `ci/validation/seed_checks/90_checks.sql` against the database afterwards and fail
when they are wrong. A plain `helm upgrade` checks nothing.

## Environments

| | Dev | Staging | Production |
| --- | --- | --- | --- |
| Source branch | `develop` | `staging` | `main` |
| Pipeline | [`ci/pipelines/dev.groovy`](../ci/pipelines/dev.groovy) | [`ci/pipelines/staging.groovy`](../ci/pipelines/staging.groovy) | operator actions `prod-dry-run`, `prod-deploy` ([`ci/pipelines/prod.groovy`](../ci/pipelines/prod.groovy)) |
| Namespace, release | `farmer`, `farmer-registry` | `farmer`, `farmer-registry` | `farmer`, `farmer-registry` (ATI oan-cluster) |
| Registry UI | `https://farmer-registry.development.oanstaging.com` | `https://farmer-registry.oanstaging.com` | `https://farmer-registry-oan.ati.gov.et` |
| Chart installed | the chart the build packaged; [`oan-chart.json`](../ci/deploy/oan-chart.json) for a deploy run by hand | the rc of the chart develop built from the same tree; [`oan-chart-staging.json`](../ci/deploy/oan-chart-staging.json) for operator actions | a staging rc that staging already ran, pinned in [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) |

The legacy staging release in namespace `far` (platform rc.544) is not touched by these pipelines.

### Dev

A merge into `develop` validates, builds and publishes the images. It then upgrades the dev release with them and
publishes the chart to oan-helm `repository/develop/`. There is no separate deploy button. Details:
[dev delivery](dev-farmer-first.md).

| `DELIVERY_ACTION` | Effect |
| --- | --- |
| `deploy` (default) | Upgrades the existing release (`ci/deploy/deploy-dev.sh`). |
| `fresh-install` | Archives both databases, uninstalls, drops them, and installs again from an empty database. Deliberate only. |

### Staging

A merge into `staging` from `develop` promotes the chart develop built from that tree. The images are the
same digests under an rc version, so nothing is rebuilt. If develop never built the tree, the build fails. The
connector and dashboard UI releases follow on the same promotion. `fresh-install` and `deploy` are operator actions
in [`Jenkinsfile.operator`](../Jenkinsfile.operator). They need protected rehearsal evidence. Details:
[merge through develop and staging](operations/merge-develop-staging.md) and
[staging upgrade](operations/staging-upgrade.md).

### Production

Production is ATI's oan-cluster, release `farmer-registry` in namespace `farmer`
([`helm/environments/prod/delivery.yaml`](../helm/environments/prod/delivery.yaml)). A merge never deploys it. On
`main` only, a person starts the operator job ([`Jenkinsfile.operator`](../Jenkinsfile.operator)), the `admin` user
approves, and [`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) runs on the Jenkins controller, the only
host ATI allows:

| `OPERATOR_ACTION` | Effect |
| --- | --- |
| `prod-dry-run` | Server dry run of the pinned chart with the prod values. Changes nothing. |
| `prod-deploy` | `helm upgrade --atomic` of the existing release to the pinned chart. Never installs a missing release. |

What it installs is fixed by [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json):

- **Chart:** a staging rc from oan-helm `repository/staging/` at a fixed commit, with its SHA-256. It is the chart
  staging already ran, so prod runs the image digests staging tested. A develop build is refused
  (`test/unit/test_oan_chart.py`).
- **Source:** `sourceCommit` (the farmer-registry commit) and `promotedFrom` (the develop build the rc promoted).
  `oan_chart.py verify` refuses an archive whose `oan.org/source-commit` or `oan.org/promoted-from` annotation differs.
- **Values:** oan-helm `environments/ati/values/{domain,hosts/farmer,farmer}.yaml` at a fixed commit, each with its
  SHA-256, then this repository's `helm/environments/prod/` layers (location, DCI signing, identity).

Every push and pull request renders this pin for ATI without a cluster (`ci/validation/check_prod_pin.sh` in the
`chart` check): checksums, source annotations, lint, oan-helm's hosts check and digest-pinned Farmer Registry images.

To release: promote the change through `develop` and `staging`. Then, by pull request into `main`, set the prod pin to
the staging rc that staging runs. Run `prod-dry-run`, get release approval, then run `prod-deploy`. The deploy refuses a
chart older than the one prod runs (`oan_chart.py require-current`).

Still to be decided:

- the backup method and when it runs (`deploy-prod.sh` takes no backup);
- the rollback policy (see [release](release.md#rollback)).

## Gates before a deploy

- Every GitHub check of the commit is green ([`ci/deploy/require-green-checks.sh`](../ci/deploy/require-green-checks.sh)).
  This includes [`ci/validation/validate.sh`](../ci/README.md#validationvalidatesh) and the chart lint and render.
- Every image the packaged chart pins pulls by digest in the target namespace (`ci/deploy/pull_check.py`).
- The installed chart matches its pin (version, SHA-256 and platform version, `ci/deploy/oan_chart.py`). An operator
  action never installs a chart older than the running one.

## Rollback and recovery

- Dev `deploy`: the upgrade is `--atomic`. If it or its hooks fail, Helm puts the previous revision back and the build
  fails.
- Staging promotion rolls back on failure (oan-helm `deliver_staging.sh`). Staging operator actions keep automatic
  rollback off across schema migrations.
- A release left `failed` is recovered by the next build without automatic rollback, so an older revision is not put
  back over database changes the failed one already made.
- A Helm rollback restores the chart and values, not data. Data is restored from a backup: on dev, the archive that
  `fresh-install` writes before it drops the databases ([dev delivery](dev-farmer-first.md#fresh-install)). On
  staging, the evidence the [staging upgrade](operations/staging-upgrade.md) requires.
