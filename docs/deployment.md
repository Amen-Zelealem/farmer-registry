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
| Pipeline | [`ci/pipelines/dev.groovy`](../ci/pipelines/dev.groovy) | [`ci/pipelines/staging.groovy`](../ci/pipelines/staging.groovy) | [`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy); operator actions `prod-dry-run`, `prod-deploy` ([`ci/pipelines/prod.groovy`](../ci/pipelines/prod.groovy)) as fallback |
| Namespace, release | `farmer`, `farmer-registry` | `farmer`, `farmer-registry` | `farmer`, `farmer-registry` (ATI oan-cluster) |
| Registry UI | `https://farmer-registry.development.oanstaging.com` | `https://farmer-registry.oanstaging.com` | `https://farmer-registry-oan.ati.gov.et` |
| Chart installed | the chart the build packaged; [`oan-chart.json`](../ci/deploy/oan-chart.json) for a deploy run by hand | the rc of the chart develop built from the same tree; [`oan-chart-staging.json`](../ci/deploy/oan-chart-staging.json) for operator actions | the chart the main build packaged (`<version>-rc.<n>`); the chart pinned in [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) for operator actions |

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

### Promote button

In Actions, run **Promote branch** and pick `develop to staging` or `staging to main`. It moves the target branch to the
newest commit of the source branch, without a pull request or a merge commit. It never forces.

**`staging to main` installs on ATI production.** Moving `main` starts the production build, which deploys to ATI's
oan-cluster without asking again ([Production](#production)). Pick it only after the release has been approved.

- It refuses when a check of that commit is missing, running or red, and names it.
- It refuses when the target branch has commits that the source branch lacks, and lists them. Merge the target branch
  back into the source branch first, with a merge commit.
- With nothing to promote it says so and ends green. A new version number alone is nothing to promote.
- After `develop to staging` it raises the patch number in [`init.yaml`](../init.yaml) with one commit on `develop` and
  starts the checks for that commit that a push to `develop` starts (`PUSH_CHECKS` in `promote.yml`; add a new workflow
  there), because the New Dev build waits for them. A number that already differs from the one on `staging` stays.
  `staging to main` changes no number.
- It ends red when `staging` moved but the number could not be raised, and says so. Run it again: when `staging` has the
  same number as `develop`, it only raises the number. If there is newer content on `develop` by then, it asks for
  another run once the checks of the new commit are green.
- The move starts no GitHub workflow that runs on a push. The checks of the commit are the ones it already has.
- When all checks are green, and right before the move, it sets the commit status `promotion` on that commit. A rule on
  `staging` and `main` can require this status from GitHub Actions, and forbid force pushes and deletion. It cannot
  require the checks themselves: GitHub does not accept a check that was started by hand or by the button.
- The button uses the token of the workflow run, so no branch rule on `develop` may require a pull request or checks
  before a push.

### Production

Production is ATI's oan-cluster, release `farmer-registry` in namespace `farmer`
([`helm/environments/prod/delivery.yaml`](../helm/environments/prod/delivery.yaml)).

A push to `main` (the [promote button](#promote-button) with `staging to main`) runs [`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy):
validate, wait for every GitHub check of the commit, build the images from `main`'s tree as `<version>-rc.<n>`,
push them to ECR (`ci/build/publish-images.sh`, the same script develop uses), package the chart with them, then on
the Jenkins controller, the only host ATI allows, run [`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) with
`BUILT_CHART_DIR`: a server dry run, then `helm upgrade --atomic`. Last, the same archive is published to oan-helm
`repository/main/`; a failed publish marks the build unstable, since prod already runs it. There is no approval step:
get the release approved before you use the button. Publishing needs oan-helm to accept the `main` channel.

The operator job ([`Jenkinsfile.operator`](../Jenkinsfile.operator)) stays on `main` for the chart pinned in
`oan-chart-prod.json`: a person starts it and the `admin` user approves.

| `OPERATOR_ACTION` | Effect |
| --- | --- |
| `prod-dry-run` | Server dry run of the pinned chart with the prod values. Changes nothing. |
| `prod-deploy` | `helm upgrade --atomic` of the existing release to the pinned chart. Never installs a missing release. |
| `prod-rollback` | `helm rollback` to the newest earlier revision that ran (failed revisions skipped), via [`ci/deploy/rollback-prod.sh`](../ci/deploy/rollback-prod.sh). The database is not restored. |

What the operator actions install is fixed by [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json); a main
build takes only the values from it:

- **Chart:** a staging rc from oan-helm `repository/staging/` at a fixed commit, with its SHA-256. It is the chart
  staging already ran, so prod runs the image digests staging tested. A develop build is refused
  (`test/unit/test_oan_chart.py`).
- **Source:** `sourceCommit` (the farmer-registry commit) and `promotedFrom` (the develop build the rc promoted).
  `oan_chart.py verify` refuses an archive whose `oan.org/source-commit` or `oan.org/promoted-from` annotation differs.
- **Values:** oan-helm `environments/ati/values/{domain,hosts/farmer,farmer}.yaml` at a fixed commit, each with its
  SHA-256, then this repository's `helm/environments/prod/` layers (location, DCI signing, identity, capacity).

Every push and pull request renders this pin for ATI without a cluster (`ci/validation/check_prod_pin.sh` in the
`chart` check): checksums, source annotations, lint, oan-helm's hosts check and digest-pinned Farmer Registry images.

To release: promote the change through `develop` and `staging`, then to `main` with the [promote button](#promote-button). The
deploy refuses a chart older than the one prod runs (`oan_chart.py require-current`). Versions sort as SemVer, so at
the same release `1.0.15-rc.3` is older than `1.0.15-staging.12`: the version on `develop` goes up after each promotion to `staging`
([release](release.md#release-flow)), so that the next one is ahead of everything prod may run. A change to the ATI values is a pull request that moves the `values` pin in `oan-chart-prod.json`.

Still to be decided:

- the backup method and when it runs (`deploy-prod.sh` takes no backup; none for now, owner's decision 2026-12-28);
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
