# OAN Farmer Registry

The OAN extension adds Farmer, household, land, crop, livestock, membership and
identity workflows to the published OpenG2P Farmer 1.2 runtime. The candidate
uses platform **1.2.2-rc.625**. Forms use section schemas, registered widgets,
themes and language metadata; behavior uses registered extension services.
OpenG2P framework and worker sources remain unchanged.

This delivery branch composes the reviewed OAN source with the existing OAN
delivery tooling. **Promotion remains blocked.** Source checks and disposable
database rehearsals do not establish live acceptance. Read the
[candidate scope and remaining checks](docs/refactor-candidate.md) before using
historical operational instructions.

The layout follows the OpenG2P registry repositories (`OpenG2P/farmer-registry`):

| Path | Purpose |
| --- | --- |
| `farmer-extension/` | The Farmer Registry domain package, `openg2p_registry_farmer_extension`, with models, services, migrations, seed metadata, templates and ODK ingestion. |
| `ui/staff-ui/overrides/` | Registered OAN widgets and supported source overlays |
| `docker/<component>/Dockerfile` | Images built FROM the registry platform images with the Farmer extension installed: staff-api, partner-api, celery, staff-ui, db-seed, sanity-tests |
| `docker/db-seed/` | The seed image: the registry platform's db-seed with the Farmer extension's metadata, approval policy, templates, reporting views and sample loader |
| `helm/` | Environment overlays read by `ci/deploy`, plus the Farmer chart sources |
| `ci/`, `Jenkinsfile` | Jenkins delivery, source and native metadata checks |
| `integrations/` | Registry connector adapters |
| `odk/` | Source XLSForms, form builders and media |
| `test/` | `unit/` (offline, CI), `integration/` (shell harnesses, disposable DBs), `runtime/` (inside built images), `sanity/` (sanity-tests image) |
| `scripts/` | `bump-rp-version.sh`, `uninstall-registry.sh`, doc-link check and live operations tools |
| `docs/` | Current guides |

Sample data lives only in [openg2p-data](https://github.com/Centre-for-Open-Societal-Systems/openg2p-data).
The db-seed image's sample loader (`docker/db-seed/load_sample_data.py`, run only with
`LOAD_SAMPLE_DATA=true`) reads the sample people from Master Data's API and their farm facts
from the ETH-OAN pack. It enters each person as a farmer intake and approves it like any other:
stage 1 as `alex.carter`, stage 2 as `nina.patel`, signed in through the staff portal's sign-in
with the chart's sample-user password (`global.aweApproverUserPassword`); never the password grant,
never a Keycloak change. Besides the chart's intake-seed settings it needs `STAFF_IAM_URL` and the
`MDS_*` client settings on the db-seed Job. No environment enables it (`ci/deploy/deployment.py`
rejects `LOAD_SAMPLE_DATA`, `LOAD_GEO_DATA` and `LOAD_IMAGES`); New Dev already holds the 21 sample
farmers, entered and approved the same way.

Helm ownership is centralized in
[OAN oan-helm](https://github.com/Centre-for-Open-Societal-Systems/oan-helm).
The [deployment profile](ci/deploy/oan-chart.json) pins an immutable chart and
SHA-256 checksum. Dashboard UI/API and connector releases have independent
owners; this candidate does not replace their running releases.

The Fayda ID is typed on the intake form and approved like every other value;
the record is then verified with the platform's `id-authentication` widget and
core's registrant authentication (no OAN verification code). A typed value alone
does not establish verification. Offline ODK identity evidence remains
unverified until normal approval.

For delivery tests, install `ci/validation/requirements.txt` and run
`python -m pytest` (runs `test/unit`). Native extension and repeatable metadata checks
run against the published runtime in CI. See [the documentation index](docs/README.md),
[native ODK intake](docs/odk-native-intake.md), [the Pula intake contract](docs/pula-intake.md), [the ATI Imported Records intake contract](docs/imported-records-intake.md) and
[dev delivery](docs/dev-farmer-first.md).

CI / CD Build

Following are the images which are created by the CI / CD pipeline from this repo
1. Celery image - pulled from the openg2p RP
2. DB seed image - created from openg2p-data repo
3. partner-api image - pulled from the openg2p RP
4. staff-api image
5. staff-ui image

Local acceptance runs serially: Commons + Farmer + Crop, then Commons + Farmer +
Livestock. Existing dev and staging deployments are unchanged by publication
of this candidate.

## Registry development

Adding or changing a register, table, widget, section/tab, or field-level
validation in `farmer-extension/`? See the
[developer guide to building a register](docs/development/building-a-register.md)
for the end-to-end workflow, the folder-by-folder map of
`farmer-extension/`, and a checklist of metadata contracts that fail
silently instead of erroring.

## Branches, environments and promotion

| Branch | Purpose | Deploys to |
| --- | --- | --- |
| `develop` | Integration branch. Every change is a pull request into `develop`. | New Dev |
| `staging` | What runs on staging. Changes only through the promote button. | staging |
| `main` | Released code; release tags are cut here. | ATI production |

1. Branch from `develop` (`feat/...`, `fix/...`, `ci/...`, `docs/...`) and open the pull request against `develop`. Merge once the checks are green and the change is reviewed.
2. The merge builds and delivers to New Dev automatically.
3. **Promotion:** a maintainer runs **Promote branch** in Actions with `develop to staging` ([promote button](docs/deployment.md#promote-button)), so `staging` gets exactly the commits New Dev ran. The move of `staging` builds and delivers to staging. The button then raises the patch number in `init.yaml` on `develop`. Staging builds are started only by that move, never by a branch scan.
4. Never commit to `staging` directly. A fix goes into `develop` first and is promoted.
5. Release: **Promote branch** with `staging to main`, only after staging sign-off and approval of the release, because this installs on ATI production. Then tag.

Requested protection (set by an organisation admin): on `develop` no force push and no deletion, but no required pull request or checks, because the promote button commits the new version there; on `staging` and `main` the commit status `promotion` from GitHub Actions required, no force push and no deletion, but no required pull request, because the promote button moves them directly. The default branch should be `develop`.

**This repository**

- Jenkins job: OAN Registries & Dashboard » farmer-registry
- `develop`: builds, publishes and deploys to New Dev (namespace `farmer`)
- `staging`: promotes the chart and images New Dev ran for this tree to staging, then the connector and the dashboard UI
- Versions: `eoan/<repo>/<component>-<platform version>:<init.yaml version>-develop.<build>` on `develop`; staging promotes those same digests under a `<version>-staging.<n>` chart; a release is `<version>` from `main` (OpenG2P versioning: `-develop.N`, `-rc.N` pre-releases)
