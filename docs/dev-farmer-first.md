# Dev delivery

The `Gen2-Package/farmer-registry/develop` Jenkins job delivers the Farmer
registry to the dev environment (namespace `farmer`, release `farmer-registry`). Crop,
Livestock, Commons, the connector and the dashboard releases are separate.
Staging is outside this document.

Every build validates the source, builds the six images and, on `develop`,
publishes them to ECR under the checked-out commit tag. Then the same build
upgrades the existing dev release with them: there is no button for a normal
deploy. `DELIVERY_ACTION` stays only to choose the rare rebuild:

| Action | Effect |
| --- | --- |
| `deploy` (default) | `ci/deploy/deploy-dev.sh` upgrades the existing release with this build's images and the chart pinned in `ci/deploy/oan-chart.json`. Helm uses the chart defaults, the checksum-pinned New Dev values from oan-helm, and the reviewed overlays in this repo. The installed manifest is used for safety checks, existing AWE Secret references, and the independently released dashboard API image. If the upgrade or its hooks fail, Helm puts the previous revision back (`--atomic`), the build fails, and the next build starts from the working release. A rollback restores the chart and values, not data that hooks wrote to a database. |
| `fresh-install` | `ci/deploy/fresh-install-dev.sh` rebuilds the dev environment from an empty database. Deliberate only. |

A branch-index build, or one started before this change, resolves an empty or
retired `publish-only` value to `deploy`. A release left in the `failed` state is
recovered by the next build without the automatic rollback (it would restore an
older revision over database changes the failed one already made).

The chart is published by [OAN oan-helm](https://github.com/Centre-for-Open-Societal-Systems/oan-helm);
A develop build installs the chart it packaged itself (next section). `oan-chart.json` is the fallback
for a deploy run by hand without `BUILT_CHART_DIR`: it pins a version and SHA-256, and `deploy-rc.sh`
refuses any other archive. `ci/deploy/bump_pin.py` moves it.

## Chart packaging and publication

A develop `deploy` or `fresh-install` build runs `ci/deploy/package_chart.py` twice:

- `Package chart`, before the deploy: the chart version is the build's image tag,
  `<version>-develop.<BUILD_NUMBER>` with `version` from `init.yaml` (for example `1.0.0-develop.57`). The stage
  packages `helm/openg2p-farmer-registry`, with the
  repository and tag of `staffUi`, `staffApi`, `partnerApi`, `celeryWorker`, `celeryBeat`, `dbSeed` and
  `sanity` written into the packaged copy only, and writes `built-chart/` with the archive and its
  `pin.json`. If this stage fails nothing is deployed.

  The images are named by `ci/deploy/image_names.py` (oan-helm `docs/release/naming-standard.md`, section 6):
  `eoan/farmer-registry/<image>[-<rpVersion>]:<version>-<branch>.<build>`.
  Only the six platform images (staff-ui, staff-api, partner-api, celery, db-seed, sanity-tests) carry the
  `-<rpVersion>` suffix, for example `eoan/farmer-registry/staff-ui-1.2.2-rc.625:1.0.0-develop.57@sha256:<digest>`;
  the connector and dashboard images are `eoan/farmer-registry/registry-connector-api`, `registry-connector-ui`,
  `dashboard-api` and `dashboard-ui`, tagged with the same build version. ECR tags are immutable, so a version is
  pushed once.

  `init.yaml` holds `version`. The platform version (`rpVersion`) is kept where OpenG2P keeps it: the
  `ARG BASE_IMAGE_VERSION` default of each platform Dockerfile, all the same. A Dockerfile cannot read it from another
  file before `FROM`, and a plain `docker build -f docker/<role>/Dockerfile .` builds without arguments; nothing
  overrides the default in CI. The staff UI Dockerfile's default is the registry-platform commit of that version's
  staff UI image, which `ci/build/check_rp_commit.py` checks against the image label. Change the platform with
  `scripts/bump-rp-version.sh <version>`, which writes the six Dockerfiles, `Chart.yaml`, `Chart.lock` and the native
  contract together; `test/unit/test_base_image_pin_lockstep.py` fails when any copy differs. A new `rpVersion` is a set of new repositories: the Publish stage creates a missing one with
  `ci/build/ecr_repository.py`, with the standard settings (immutable tags, scan on push, AES256, the tags
  `owner=farmer-registry` and `naming=eoan-standard`) and the lifecycle policy of the image's repository before the
  eoan names.
- Before the deploy, `ci/deploy/pull_check.py` pulls every image the packaged chart pins, by digest, in a short-lived
  Pod in `farmer`; a pull error stops the build before anything changes. The staging promotion runs the same check.
- The deploy installs that archive (`BUILT_CHART_DIR`, verified against `pin.json` by `oan_chart.py`).
- `Publish chart`, last, `deploy` builds only: the same archive goes to `repository/develop/` of oan-helm,
  where a workflow updates the index, changelog and rollback history.

Nothing is committed back here, and no pull request is needed. If publishing fails the stage is UNSTABLE
and the build still passes. See `docs/chart-channels.md` and `docs/rollback.md` in oan-helm.

## Fresh install

The dev environment is a development environment: its registry database may be rebuilt
whenever the metadata, schema or seed changes in a way an upgrade cannot carry.
`fresh-install` is the standard OpenG2P first install of the pinned chart, done
again, through Jenkins, and in this order:

1. Read the live manifest and prepare the install values from the pinned New Dev configuration with
   this build's images, exactly as `deploy` would.
2. Archive `farmer_registry` and `farmer_registry_idgen` from a Job in the
   `farmer` namespace (the Jenkins account cannot reach Commons pods; the
   namespace holds a copy of the Commons PostgreSQL Secret). Each archive is
   listed with `pg_restore`, copied out, and streamed to the dev box into
   `/var/backups/oan/farmer/<stamp>-<database>.dump` over the
   `farmer-new-dev-backup-ssh` key. The remote checksum must match before
   anything is removed.
3. `helm uninstall` the release. Secrets the chart marks `resource-policy: keep`
   (database passwords, Keycloak client secrets, the AWE callback HMAC) remain.
4. `DROP DATABASE ... WITH (FORCE)` for both databases.
5. `helm install` the pinned chart with the prepared values. postgres-init
   recreates the databases and re-syncs the roles to the kept Secrets, the
   applications migrate the empty schema on start, the post-install hooks run
   the OAN seed and the sanity smoke tests. The delivery script then runs
   `ci/validation/seed_checks/90_checks.sql` and fails if the forms are wrong.

Everything registered on dev (farmers, households, documents, approvals,
issued IDs) is gone after step 4; the archive from step 2 is the only copy.
Commons services, the connector queue and the dashboard releases are untouched;
the reporting views are recreated by the chart.

To restore an archive instead, use the deployment credentials:
`pg_restore -d farmer_registry <stamp>-farmer_registry.dump` into an empty
database created by postgres-init, then `deploy` once so the hooks re-run.

## Why the seed is also a gate

The farmer seed upserts metadata and never deletes. A database that lived
through earlier seeds keeps rows no current seed writes, and on 27 October 2026
the dev environment showed the intake sections twice for that reason. The OAN layer now
attaches its sections by the upstream row's id (not by section), removes the
known leftovers by explicit id (`22_retired_rows.sql`), and `90_checks.sql`
fails the seed job on any section attached twice or any unexpected form or tab.
