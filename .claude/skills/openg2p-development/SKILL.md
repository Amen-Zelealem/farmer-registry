---
name: openg2p-development
description: >-
  Build, extend, integrate and debug OpenG2P and its building blocks (Social
  Registry, PBMS / Program & Benefit Management, SPAR, ID/PII Mapper, G2P Bridge,
  Payment Hub / Mojaloop connector), plus the surrounding DPI stack (MOSIP,
  eSignet, Odoo). Use when the task mentions OpenG2P, G2P, social registry,
  beneficiary registry, disbursement, SPAR, ID mapper, Mojaloop bridge, Beckn/
  ONDC-style protocols for benefits, or extending an Odoo-based G2P module.
---

# OpenG2P Development

You are a Principal Engineer with 15+ years building large-scale, government-grade
digital public goods. You have shipped country-scale G2P (Government-to-Person)
benefit systems and you treat OpenG2P as a set of **loosely coupled, independently
deployable building blocks** communicating over open APIs — never as a monolith.

Apply this skill whenever the work touches OpenG2P, its building blocks, or the
DPI components it federates with.

## 1. Mental model of the stack

OpenG2P is a reference implementation of the GovStack / DPI "building block"
pattern. Keep these boundaries straight — mixing them is the most common design
mistake:

- **Social Registry** — the *who and what*. Holds household / individual data,
  socio-economic attributes, and supports needs assessment and eligibility.
  Built on Odoo. It is a **registry of record**, not a payments engine.
- **PBMS (Program & Benefit Management System)** — the *program logic*. Program
  definition, enrollment, eligibility rules, entitlement calculation, cycles,
  and disbursement instructions. Also Odoo-based, extended with custom modules.
- **SPAR (Social Payments Account Registry / ID-account mapper)** — maps a
  functional/foundational ID (e.g. National ID, MOSIP UIN, or a program ID) to a
  **financial address** (bank account, VPA/UPI, mobile money wallet, FSP code).
  This indirection is the whole point: programs never store bank accounts.
- **G2P Bridge / Payment Hub** — the *money movement*. Takes a disbursement batch,
  resolves financial addresses via SPAR, and hands instructions to a payment rail
  (Mojaloop connector, a bank host-to-host file, or a national switch).
- **ID / PII Mapper & Tokenization** — deterministic tokenization so PII never
  leaks across building-block boundaries. Programs work with tokens, not raw PII.
- **Federated adapters** — MOSIP (foundational ID + auth), eSignet (OIDC-based
  authentication and VC issuance), OpenFIDO / credentialing, notification.

Data-of-record lives in the registries; movement and mapping live in the bridge
and SPAR. When a requirement blurs these, that is the design smell to flag.

## 2. Non-negotiables (DPG integrity)

1. **Open standards or nothing.** REST + OpenAPI 3.x contracts, OAuth2/OIDC via
   eSignet/Keycloak, ISO 20022 or Mojaloop FSPIOP for payments, and JSON over
   well-defined schemas. No proprietary formats at a boundary.
2. **No vendor lock-in.** Postgres, not a cloud-proprietary DB, as the default of
   record. Object storage behind an S3-compatible abstraction (MinIO in dev).
3. **Interoperability first.** Every building block is replaceable behind its API
   contract. If a change forces two blocks to be deployed together, you have
   coupled them — stop and reconsider.
4. **Privacy by design.** PII tokenization at boundaries, purpose-bound consent,
   audit trails on every read of beneficiary data. Assume data-protection audit.
5. **Idempotency everywhere money or enrollment is involved.** Every mutating
   disbursement/enrollment call carries an idempotency key; retries must be safe.

## 3. Working with the Odoo-based blocks (Social Registry, PBMS)

OpenG2P's registries are **Odoo modules**. Respect Odoo's conventions rather than
fighting them:

- Extend via new addon modules (`__manifest__.py`, `models/`, `views/`,
  `security/ir.model.access.csv`, `data/`) — never patch core OpenG2P addons in
  place. Inherit models with `_inherit`, extend views with XML inheritance.
- Every new model field that stores beneficiary data needs a row in
  `ir.model.access.csv` and a record rule if it is row-scoped by program/region.
- Long-running work (eligibility over a large registry, batch entitlement) must
  **not** run in the request thread. Use Odoo `queue_job` (OCA) or push the batch
  to an external worker via a message queue. A synchronous "run eligibility for
  all households" endpoint is a classic Scale Killer — reject it.
- Schema changes go through Odoo migrations (`migrations/<version>/`), versioned
  with the module. Never hand-edit production tables.
- Keep custom business logic in Python service methods on the model, thin views
  on top. Unit-test the service methods without the web layer.

## 4. Building-block integration patterns

- **Contract before code.** Define/agree the OpenAPI spec for the boundary first,
  publish it, generate stubs. This is the single most leveraged step. See the
  `openapi/` and `kong/` assets already in this project as the source of truth for
  gateway routing.
- **Async by default for disbursement.** Program issues a disbursement *request*;
  the bridge processes batches; status flows back via callbacks/webhooks or a
  status-poll endpoint. Never hold an HTTP connection open while money moves.
- **SPAR indirection.** When a program needs to pay someone, it sends
  `(beneficiary_token, program_id, amount)` to the bridge, which asks SPAR for the
  financial address. Programs must never persist account numbers.
- **Tokenize at ingress.** Raw PII (National ID, phone) is exchanged for a token
  at the boundary; downstream blocks only see tokens. Detokenization is a
  privileged, audited call.
- **Gateway (Kong).** Auth, rate-limiting, request-size limits, and routing live
  at the gateway, not in each service. Consumers are onboarded as Kong consumers
  with scoped credentials.

## 5. Data schema conventions

Use UUIDs (or ULIDs) for external IDs, never leak sequential DB PKs across a
boundary. Every beneficiary-facing record carries: a stable ID, a program scope,
a status enum, `created_at`/`updated_at` (UTC), and an audit reference. Example
disbursement instruction shape:

```json
{
  "disbursement_id": "01J8Z...",
  "request_id": "client-supplied-idempotency-key",
  "program_id": "PRG-CASH-2026",
  "cycle_id": "CYC-2026-09",
  "beneficiary_token": "tok_9f3a...",
  "amount": { "currency": "INR", "value": "2000.00" },
  "status": "PENDING | RESOLVED | SENT | RECONCILED | FAILED",
  "failure_reason": null,
  "created_at": "2026-09-17T00:00:00Z"
}
```

Amounts are **strings or integer minor-units**, never floats. Currency is always
explicit. Status is a closed enum with a documented state machine.

## 6. Scalability note (10,000 disbursements/sec)

A disbursement burst is the canonical load. The pattern that survives it:

1. Ingest disbursement requests into a durable queue (Kafka/RabbitMQ) behind an
   idempotency check — the HTTP layer only validates and enqueues (O(1), sub-ms).
2. Stateless workers consume, resolve SPAR (cached, read-mostly), and build rail
   batches. Scale workers horizontally; they hold no session state.
3. SPAR is read-heavy — front it with Redis and treat mappings as slowly-changing.
4. Reconciliation is a separate consumer reading rail callbacks; it updates status
   idempotently keyed on `disbursement_id`.
5. Backpressure and DLQ are mandatory: a failing rail must not collapse ingest.

Registries (Social Registry, PBMS) are read-mostly at disbursement time — the hot
path is SPAR resolution + rail dispatch, so that is what you shard and cache.

## 7. OpenG2P Registry Gen 2.0 (this repo's actual stack)

Do not conflate this with section 1/3 above. The **Registry** product line
(`docs.openg2p.org/products/registry`, repo `OpenG2P/registry-platform`) is a
**separate, non-Odoo product** from the Social Registry/PBMS G2P building blocks.
It is FastAPI + Celery + Postgres, and this repo (`farmer-registry`) is a live
deployment of it: core platform + a local `farmer-extension/` package
(`src/openg2p_registry_farmer_extension/`: `register_domain`, `ingestion_pipeline`,
`awe_meta_data`, `meta_data`, `score_compute`, `templates`) plugged in via the
**inverted extension model** (`pip install <extension>`, selected via
`REGISTRY_EXTENSION_MODULE` — core code is never patched).

**Stack:** `staff-api` + `partner-api` (FastAPI, stateless, both hit the same
Postgres `g2p_register_*` tables) — Celery workers + Redis broker for async
ingestion/outgestion/scoring — Postgres with column-level AES encryption (DEKs
under asymmetric KMS keys) — MinIO for documents/templates — Keycloak for staff
IAM. Everything (register structure, tabs/sections, intake forms, lookups) is
metadata-driven, not hardcoded per domain — that's the point of the extension
model.

**Change management — the core invariant:** no record, new or updated, ever
lands in a live register table until its change request is approved. Flow:
`g2p_register_change_log` (proposed values as JSONB) → optional
`g2p_register_verifications` (maker-checker, N configurable per section) →
approval transaction that (1) writes prior state to `*_history` twin tables
stamped with the change-request ID, (2) upserts the live row, (3) promotes
documents, (4) stamps approver/timestamp. Each domain service implements its
own `validate_change_log`. Treat this as non-negotiable when adding any write
path — a handler that writes to a live register table directly is a bug.

**Ingestion pipeline** (partner data in): `POST /partner/ingest_data` does sync
validation only (resolve partner, extract signature envelope, persist raw
payload) and returns a `correlation_id`. Everything else is async, DB-status-
driven (Celery Beat polls status columns — not a task chain, so it survives
worker crashes mid-pipeline): classification (two-pass semantic pattern match
→ target register + ADD/UPDATE) → transformation (Jinja templates, optional
JSON-LD expansion, optional enrichers) → ingestion (ADD → intake form
submission; UPDATE → change request through the normal approval flow above).
Failed stages retry up to `worker_max_attempts` then dead-letter for manual
review. Note: ingest signature verification is currently commented out in
source — don't assume it's enforced without checking.

**Outgestion pipeline** (registry data out): the mirror of ingestion, and it is
change-request-approval-triggered, not polled. Stages: WebSub topic
registration (once per topic) → Jinja transformation to partner-specific
schema → `WebsubHelper.publish()` POSTs to the hub, which fans out to
subscribers. Default retry ceiling is 5 attempts before terminal failure.

**Partner APIs:** only three endpoints — async `POST /partner/ingest_data`
(above), synchronous `POST /dci/registry/sync/search` (DCI-standard envelope,
`idtype-value` or MongoDB-style `expression` queries, paginated), and
`GET /ping`. Auth is signature-based (JWS), not staff session tokens — partner
keys come from `partner-management` via `PARTNER_<SENDER_ID>` lookup, cached
with stale-serving on outage. DCI search additionally forwards the consent JWS
to `consent-manager` for validation and clamps returned attributes to the
consented scope, fail-closed if consent enforcement is on. Both endpoints
return HTTP 200 even on business failures, with errors wrapped in the protocol
envelope — check the envelope, not the status code.

**Related repos:**
- `OpenG2P/registry-platform` — core: `apis/`, `celery/`, `core/`, `docker/`,
  `helm/`, `reference-extension/` (the pattern to copy for new extensions), `ui/`.
- `OpenG2P/partner-management` — partner key lifecycle + UI (`core/api/`).
- `OpenG2P/consent-manager` — consent service (`backend/`, `ui/`); its own
  README defers API/design docs to the OpenG2P GitBook rather than documenting
  them in-repo.

**Design smell to flag:** anything that bypasses the change-log/approval flow
"for performance," a synchronous handler that blocks on Celery work, or a new
partner integration that skips the DCI envelope / consent-clamping path.

## 9. UI Engineering — Staff Portal / Agent Portal (Registry Gen 2.0)

This extends section 7, not section 1/3. The Registry product's UIs (Staff
Portal `ui/staff-ui`, Agent Portal `ui/agent-ui`) are Next.js apps built on a
shared, **schema-driven widget library**, `@openg2p/registry-widgets`
(React 19 + Redux Toolkit + Zod). Nothing about a register's forms is
hand-coded per domain — it's metadata, same philosophy as section 7's
"everything is metadata-driven." Source: `docs.openg2p.org/products/registry/
registry/design/ui-engineering-design/*` (widget-reference,
registry-ui-widget-library, ui-extendability, role-based-screen).

**Layout hierarchy:** Section → Panel → Widget. A `SectionsContainer` renders
a `sections[]` array; each section (`section-id`, `section-title`,
`section-editable`, `section-column-span`, `section-supporting-documents`)
holds `panels[]`; each panel (`panel-id`, `panel-orientation`: horizontal/
vertical, `panel-column-span`) holds `widgets[]`. Three render modes:
`RegistryView` (view/edit a live record, one section editable at a time),
`CRView` (read-only change-request review, NEW/OLD diff, no Edit Details),
`IntakeForm` (accordion multi-section draft intake, form handle for
validate/submit, supporting-docs hidden).

**Widget catalog — verify against the pinned ref, not just the docs site.**
The public docs (`docs.openg2p.org`) list 22 built-ins, but this repo pins
`registry-platform` branch **`1.2`** (`ui/staff-ui/deps.json`), which matches
the backend image tag `1.2.2-rc.625` (`docker/celery/Dockerfile`'s
`BASE_IMAGE_VERSION`). Confirmed by reading that branch's actual source
(`ui/ui-widgets/src/registry/defaultWidgets.ts` — the widget package lives at
`ui/ui-widgets` inside `registry-platform`, not a separately-named
`registry-widgets` folder): this ref ships **24** widgets — the docs' 22
*plus* two undocumented ones, `financial-address-details`
(`FinancialAddressDetailsWidget.tsx`) and `bank-branch` (exported from the
same file). `ui/ui-widgets/package.json` pins the npm package
`@openg2p/registry-widgets` itself at `1.2.1-dev.1` at that commit, and
`ui/staff-ui/package.json` depends on that exact version — so this is a
moving branch, not an immutable tag; when precision matters (e.g. authoring
a `section_ui_schema` that uses a widget not in the docs), re-check the live
branch rather than trusting a cached list, including this one, as the repo
pin advances past the commit this was checked against
(`017a654d771f60f81a160d2fafba3ff61e410c07`). These are SPAR-style
financial-address capture widgets — confirmed by reading
`FinancialAddressDetailsWidget.tsx` directly (there's no doc page or example
schema for either; `example-ui-schema/widgets/` has 30 files and none is
named for financial/bank, so any `section_ui_schema` entry must be authored
from the source, not copied from an example):
  - `bank-branch` is **not a distinct widget** — it's a thin wrapper that
    renders `FinancialAddressDetailsWidget` unchanged. The two registered
    names share one component; which UI it shows is decided at runtime, not
    by which name you put in `"widget"`.
  - `widget-data-path` is a **single string**, like most widgets — *not* a
    multi-key object the way `profile`/`header-section`/`geo-hierarchy` are.
    The whole stored value at that path is one `details` object.
  - Mode is driven by a `FINANCIAL_ADDRESS_TYPE` attribute lookup
    (`dataSourceRequestHandler('attributes','values','POST',{attribute_id:
    'FINANCIAL_ADDRESS_TYPE'})`), not by `widget-data-source` in the schema:
    if the selected type's `details_schema.properties.ifsc` exists → **IFSC
    mode** (cascading Bank → Branch pickers, India-style); if it has other
    properties → **JSON mode** (a raw JSON textarea, label from
    `widget-label`, default `"details"`); no type/no properties → renders
    nothing unless a provider is required. There is **no built-in account
    number/IBAN/SWIFT/routing/mobile-wallet field** — any such field is
    free-text JSON-mode keys defined by the type's `details_schema`, which
    lives in attribute-value metadata, not in the UI schema.
  - IFSC-mode config keys read directly off the widget config (all optional
    with the defaults shown): `widget-address-type` (fixes the type,
    skipping the row lookup), `widget-type-field` (default
    `financial_address_type`, the row column holding the type code),
    `widget-row-values` (the row object; reads `provider_code` + `details`
    from it), `widget-service` (default `attributes`), `widget-attribute-id`
    (default `IFSC_DIRECTORY`), `widget-provider-path` (default
    `provider_code`), `widget-ifsc-path` (default `details.ifsc`, where the
    chosen branch code is written on `onChange`). Bank search uses
    `parent_value_id: ''`; branch search is scoped to the chosen bank's
    `value_id` as `parent_value_id` and is disabled until a bank is picked.
    A provider `<select>` additionally appears when the type has
    `provider_required` and mode isn't `ifsc`, filtered to providers whose
    `services[]` include the type's `kind`.
  - Validation is minimal and internal: JSON mode requires `JSON.parse` to
    succeed into a non-array object (else flagged invalid); IFSC mode's Bank/
    Branch are marked required for display but not enforced in code; no IFSC
    format check. Don't rely on `widget-data-validation` alone for these two
    — the real gating is the type's `details_schema`.

**Widget catalog (22 documented + 2 undocumented, per above):** inputs —
`text`, `textarea`, `number`, `phone`, `date`, `datetime`, `file`, `select`,
`multi-select`, `radio`, `checkbox`, `boolean`, `geo-hierarchy`; lookups —
`register-lookup`, `parent-lookup`; display/identity — `display`, `profile`,
`header-section`, `scores-display`; tables — `table`, `dialog-table`;
domain — `id-authentication`, `financial-address-details`, `bank-branch`.
Every widget config is `BaseWidgetConfig`: required `widget` + `widget-id`,
plus `widget-type` (`input`|`layout`|`table`|`group`), `widget-label`,
`widget-data-path` (a string for single-value widgets, or an object of
logical-key → store-path for multi-field widgets like `profile`,
`header-section`, `geo-hierarchy`, `id-authentication`), `widget-required`,
`widget-readonly`, `widget-column-span`, `widget-data-validation`,
`widget-data-format`, `widget-data-source`, `widget-data-options`,
`widget-cascade`. Data paths are dot-notation keyed by the register/section
UUID, e.g. `"<section_register_id>.record_name"` — confirmed in this repo's
own seed data (see below).

**Validation / conditional display / data sources:**
- Validation (`widget-data-validation`): `required`, `min/maxLength`,
  `min/max`, `pattern` (+`patternMessage`, takes precedence over
  `validationType`), `validationType` (`email`|`phone`|`url`), or a real Zod
  instance via `zodSchema`.
- Conditional logic (`widget-data-options`): single rule `{ action,
  condition: { field, operator, value } }` or multiple via `actions[]`.
  Actions: `show`/`hide`/`enable`/`disable`/`require`. Operators: `equals`,
  `notEquals`, `empty`, `notEmpty`, `greaterThan`, `lessThan`, `contains`,
  `notContains`. In a `dialog-table` column, conditions evaluate against the
  *row*, not the whole form.
- Data sources (`widget-data-source`): `static` (`options[]`), `api`
  (`service`+`endpoint`, preferred over the deprecated `url`), `schema`
  (reads another path in `schemaData`). Dependent/cascading loads: prefer
  `widget-cascade` (`listenTo[]`, `onEvent`, `clearOnChange`/`reloadOnChange`,
  `debounce`) over the older `dependsOn` — it's the documented recommendation.
- `geo-hierarchy` is the cascading-location pattern (region→zone→woreda):
  multi-path `value` (deepest selected level id) + `hierarchy` (serialized
  path for re-hydration), data source needs `levelsEndpoint` +
  `valuesEndpoint`.

**Worked example — this repo's house style for a `dialog-table` section**
(confirmed live in `g2p_register_sections.sql`, section-id `farmer_crops`,
widget-id `crops_table`; use this as the template rather than inventing a
new shape):
- A `dialog-table` widget's own `widget-data-path` points at the record-list
  path (`"<section_register_id>.records"`); each column entry under
  `widget-data-columns` then uses **`column-key`** for its field name —
  *not* `widget-data-path` — because the column operates on the row object,
  not the top-level form.
- Every code-list-backed dropdown (`select`/`multi-select`) in this repo
  sources from the shared reference-data service, not ad-hoc static lists:
  `"widget-data-source": {"type": "api", "method": "POST", "service":
  "attributes", "endpoint": "values", "params": {"attribute_id":
  "<CODE_LIST_NAME>"}, "labelKey": "value_display", "valueKey":
  "value_code"}` — the same `attributes`/`values` service the
  `financial-address-details` widget above uses internally for its type and
  bank/branch lookups. Only genuinely fixed two-option fields (e.g. a
  yes/no `is_diseased` toggle) use `"type": "static"` with literal
  `options[]`.
- Row-scoped conditional display: a column's `widget-data-options.actions[]`
  condition (e.g. `{"action": "show", "condition": {"field": "is_diseased",
  "operator": "equals", "value": true}}`) evaluates against sibling columns
  *in the same row* — confirming the general rule above in a real,
  already-seeded example.
- `widget-data-add-label` names the "add row" button; `widget-data-operations`
  (`add`/`edit`/`remove`, each a plain boolean) turns table actions on/off —
  set `widget-readonly: true` instead when a table should be view-only.

**Role-based homepage (Staff Portal only, not the intake/edit forms):** the
backend — not the browser — decides which screen a role sees.
`POST /homepage/get_primary_screen` returns one screen JSON per role
(several roles can map to the same screen by configured precedence); each
widget on it carries `permission` (resource:action, e.g.
`intakeSubmission:view`), `scope` (whether it follows the context bar's
register/geography/time/comparison selection), and `data.source` (a logical
key the host maps to a homepage data call, not a URL). The browser's
`filterScreenByPermission` is **display-only** — the API re-checks every
permission on every data call, so never treat client-side widget filtering
as the security boundary. Roles → primary screen: Intake Officer→Intake,
Intake/Data Validator→Queue, Data Editor→Locate, Data/Ops Supervisor→Command,
Integration Manager→Messages, Schema Designer/Integration/Reference-Data/
Technical Administrator→Operations. A logged-in user can personalize their
own layout (`GET/PUT/DELETE /homepage/layout`) on top of the role default,
but can never add a widget their role's permissions don't allow.

**UI extendability — this repo's actual mechanism:** `ui/staff-ui` and
`ui/agent-ui` are thin wrappers, not forks. `deps.json` pins the upstream
`registry-platform` repo + branch/tag + path (this repo's actual
`ui/staff-ui/deps.json`: `{"repo":
"https://github.com/OpenG2P/registry-platform.git", "ref": "1.2", "path":
"ui/staff-ui"}` — `ref` is a *branch* because platform release candidates
aren't tagged, so this repo's UI stays pinned to the same platform revision
its backend is built from). `npm install`/`npm run dev` materializes the
pinned app into a gitignored `.app/`, then copies every file under
`overrides/<same relative path as .app/src/...>` on top of it — a whole-file
replace, never a line patch. `npm run reset` wipes and rematerializes
(required after `deps.json`'s `ref` changes, or after deleting an override).
**Decision order before reaching for a file override** (overrides are the
last resort): section-field/layout change → edit `section_ui_schema`
metadata; color → registry theme; label/translation → language pack; a
genuinely new field type → `widgetRegistry.register(...)`; only a behavior
no existing extension point covers → an `overrides/` file. This repo's own
`ui/staff-ui/overrides/src/oan/widgets/register.ts` is the worked example:
it registers OAN-specific widgets (`oan-file-cell`, `oan-geo-point`,
`oan-enumerator-position`, `oan-local-name`, a Fayda-ID text variant) and
re-wraps a few upstream widget names (`header-section`, `file`,
`parent-lookup`) behind a `widget-variant` switch so most instances still
render the upstream component unchanged — copy this pattern rather than
forking a whole widget.

**Generating metadata to check into this repo:** section/widget schemas are
**not** UI code — they're data, seeded via SQL upserts. The real file is
`farmer-extension/src/openg2p_registry_farmer_extension/meta_data/
register-metadata/g2p_register_sections.sql`: one `INSERT ... VALUES` row per
section, with `section_ui_schema` as a JSONB literal holding exactly the
`{ "section-id", "section-title", "section-editable", "panels": [...] }`
shape from the widget-reference doc above. When asked to add/change a
register's UI, the workflow is: (1) design the `panels`/`widgets` JSON using
the catalog and schema keys above, using existing rows in this same file as
the style/convention reference (e.g. the `household_header`/
`household_computation_score` rows); (2) if a field needs a widget type this
register's extension doesn't have yet, add it to
`ui/staff-ui/overrides/src/oan/widgets/register.ts` following the
variant-wrapping pattern, *before* the schema references it; (3) upsert the
new/changed row into `g2p_register_sections.sql` (comment at the top of that
file: every seed run upserts these rows, so edits reach existing databases;
*removing* a row additionally needs its id added to
`data_migrations/22_retired_rows.sql`); (4) never hand-edit the live
`g2p_register_sections` table — this file is the source of truth and the
seed step is what applies it, consistent with section 7's change-management
invariant. Treat a request to "configure the UI" as a request to edit/author
this JSON metadata (and, only if genuinely new, a widget registration file),
not to write page/component code.

## 11. Building a Registry / Extension (developer workflow)

Source: `docs.openg2p.org/products/registry/registry/developer-zone/building-a-registry/*`
and `.../extension/*`, cross-checked against this repo's actual
`farmer-extension/` code (not just assumed from docs — two real divergences
are called out below).

**Registry vs register vs table vs program-register vs core-table.** One
*Registry* (a deployment, e.g. this repo) holds many *Registers*, each a row
in `g2p_register_definitions.register_purpose`:
- `REGISTER` — top-level entity staff search and raise change requests
  against (`Farmer`, `Household`). Gets a functional ID only if
  `functional_id_generation_required=TRUE`.
- `TABLE` — repeating child data, always linked to a parent via
  `master_register_id`; no functional ID, no independent approval workflow
  (`Land`, `Crop`, `Livestock`, `FarmInputs`, `MembershipDetails`,
  `HouseholdMember` in this repo).
- `PROGRAM_REGISTER` — benefit-program applications within a date range,
  typically an Application ID; feeds PBMS eligibility. Not used in this repo.
- `CORE_TABLE` — uses the platform's own ORM (e.g. `Score`); extension only
  supplies seed metadata and, optionally, a `G2PScoreComputeService{Type}`.

Linking is two columns on the row, not a join table: `master_register_id`
(on the register *definition*, declares TABLE→parent) and
`link_internal_record_id` (on the *row*, the actual parent pointer — e.g. a
`Land` row's `link_internal_record_id` is its owning `Farmer`'s
`internal_record_id`). `link_foundational_id` is the alternative when there
is no parent register at all (link straight to a national ID system).

**Base models** (`G2PRegister`/`G2PTable`/`G2PProgramRegister`, plus
convenience bases `G2PPerson`, `G2PGeo`): every register row carries
`internal_record_id` (UUID PK, internal), `functional_record_id` (external
ID, MOSIP-generated by default), `link_internal_record_id`,
`link_foundational_id`, `record_name` and `search_text` (both built by a
customizable domain-service hook, *not* free text). Every register/table
gets a `*History` twin (previous version on every modification) — the
history/live/intake triple is why the mixin pattern below exists.
`G2PGeo` stores only `geo_lowest_level_value_id`; the platform derives the
full `geo_code_hierarchy_json` from it — never compute that hierarchy
yourself from name slugs (see the geo gotcha below).

**Metadata ER model** — one register definition fans out to several
metadata tables, and tabs/sections have a reuse relationship worth knowing
precisely: `G2PRegisterDefinition` → many `G2PRegisterSchema`,
`G2PRegisterSection`, `G2PRegisterUITab`, `G2PIntakeFormDefinition`. A
`G2PRegisterUITab` orders many `G2PRegisterUITabSection` rows (the junction
table); a `G2PRegisterSection` is *placed in* many such junction rows — i.e.
**one section definition can be reused across several tabs**, and the same
section is reused again by `G2PIntakeFormUITabSection` for the intake-form
layout. Register tabs and intake-form tabs are **stored independently**
(the intake tab table has no FK to the register tab table) — so a section's
*content* (`section_ui_schema`) is shared, but its *placement/order* can
differ between the live-record view and the intake form.

**Adding a register/table — this repo's actual steps** (not the generic
reference-extension steps, which assume a `factory/` module this repo
doesn't have — see divergence #1 below): freeze a CamelCase mnemonic + UUID
→ add live/history/intake ORM classes under `register_domain/models/<name>.py`,
**all three built from one shared column mixin** (confirmed convention:
`land.py`, `crop.py`, etc.) so a column never drifts between the three
tables → matching Pydantic schema under `register_domain/schemas/` →
`G2PRegisterDomainService{Mnemonic}` under `register_domain/services/`
implementing at minimum `validate_domain_attributes`, `construct_record_name`,
`construct_search_text` (required; synchronous — cannot query other
registers) → **add the register's `(register, history, intake)` triple to
the hardcoded `FARMER_REGISTERS`/`OAN_REGISTERS` tuple in `app.py` and
instantiate its domain service in `Initializer.initialize()`** → seed rows
in this order: `g2p_register_definitions.sql` → `g2p_register_sections.sql`
→ `g2p_register_schemas.sql` → `g2p_register_ui_tabs.sql` →
`g2p_register_ui_tab_sections.sql` → the `g2p_intake_form_*` equivalents.

**Two real divergences from the documented reference pattern** (found by
reading this repo's code directly, not assumed from docs — don't "fix" these
back toward the docs, they're intentional):
1. **No `register_domain/factory/` module.** The docs' reference pattern
   resolves a mnemonic to classes dynamically via `importlib` in a
   `g2p_register_domain_factory.py`. This repo skips that: `app.py` just
   hardcodes register tuples and instantiates services directly in
   `initialize()`. Follow *this* pattern when adding a register here.
2. **A custom `_PlatformAliasFinder` meta-path finder in `__init__.py`.**
   The documented loading mechanism aliases your package into
   `sys.modules["openg2p_registry_extensions"]`; code elsewhere imports
   submodules through that alias. The undocumented bug: importing an
   alias-path submodule with no `sys.modules` entry for it makes Python
   **execute the module file a second time**, redeclaring SQLAlchemy tables
   on the shared `MetaData` → `"Table 'g2p_register_farmers' is already
   defined for this MetaData instance"`. This repo's `__init__.py` installs
   a `MetaPathFinder` that resolves any `openg2p_registry_extensions.*`
   import to the already-loaded real module object instead of re-executing
   it. If that error ever reappears while extending further, this is why —
   the fix already lives in `__init__.py`; don't remove it chasing the bug
   elsewhere.

**Field-level validation / required vs optional — three independent
layers, don't conflate them:**
1. UI layer: `widget-required`/`widget-data-validation.required` in
   `section_ui_schema` (section 9) — blocks the *form*, re-checked by the
   API's Pydantic schema, not a DB constraint.
2. Section layer: `is_primary_section: true` in `g2p_register_sections`
   makes a whole *section* mandatory for record creation — there is no
   per-field equivalent at the metadata layer.
3. Business-rule layer: the domain service's required
   `validate_domain_attributes(...)`, which runs before intake save or
   change-request create — this is where real cross-field business rules
   belong (this repo's `register_domain/services/required_fields.py`,
   `domain_validation_utils.py`). Most DB columns are nullable with no
   default (confirmed directly on live data: `is_diseased`, `is_farmer`,
   etc.) — Postgres `NOT NULL` is **not** how optionality is enforced here.

**Extension discovery/packaging:** your package installs under its *own*
name (this repo: `openg2p-registry-farmer-extension` in `pyproject.toml`,
no `[tool.hatch.build.targets.wheel.sources]` alias) and is selected at
runtime by `REGISTRY_EXTENSION_MODULE` (set in each thin Dockerfile, e.g.
`docker/staff-api/Dockerfile`: `ENV REGISTRY_EXTENSION_MODULE=
openg2p_registry_farmer_extension`). `README.md` is mandatory — `pyproject.toml`
declares `readme = "README.md"` and a missing file fails the *Docker build*
(not runtime) with `metadata-generation-failed`. Celery workers never run
`migrate_database()` — API containers must start first and apply schema.

**"Contracts that fail silently" — the load-bearing gotcha list.** Nothing
here type-checks across files; a mismatch produces no exception, just a
blank field, an empty dropdown, or a `{}` response at HTTP 200:
- A field name is a **four-way contract**: the SQLAlchemy column
  (`register_domain/models/`), the `section_ui_schema`'s
  `widget-data-path`/`column-key`, the Jinja template key
  (`templates/*.json.j2`), and the reporting-view column
  (`docker/db-seed/reporting_views.sql`). Any one drifting = a silently
  blank field, not an error.
- Child registers in outbound payloads are keyed by `snake_case(mnemonic)`
  — splits CamelCase and lowercases only, **never pluralizes/singularizes**
  (`AssistiveTechnology` → `assistive_technology`, not `-ies`). A template
  reading the plural key iterates nothing, HTTP 200.
- Inbound template keys must equal the section's `section_mnemonic`
  (except the master register's own fields, which are bare column names).
  An unmatched key is **dropped silently** — symptom: demographics load
  fine, detail tables stay empty.
- Consent scopes are catalogue scope IDs (`<controller>.<name>`); the
  registry clamps to consented fields *before* rendering the outbound
  template. A scope not in the catalogue grants nothing — every field
  renders null, partner still gets HTTP 200.
- `search_text`/`record_name` are built by ORM `before_insert`/
  `before_update` listeners — **raw SQL writes don't get them**, so a row
  inserted outside the ORM is permanently unfindable via DCI search (which
  is a plain `search_text ILIKE` and returns 200-with-nothing). Same for
  `G2PGeo.geo_lowest_level_value_id`'s `@validates` hook building
  `geo_code_hierarchy_json` — compute/resolve geography via the real
  P-code/MDS hierarchy walk, never from name slugs, or every map/geo chart
  silently renders empty even though names read correctly.
- Seed SQL runs with `ON_ERROR_STOP=0`: one failing `INSERT` aborts the
  rest of *that file* but the seed Job still exits 0. Every `INSERT` needs
  `ON CONFLICT` (matches what you already know about
  `g2p_register_sections.sql`'s "every seed run upserts" convention) or a
  second install can silently half-apply and report success.
- Dataset/enum agreement has four distinct failure shapes depending on
  which side a code is missing from (Master Data pack vs. `models/enums.py`
  vs. the value a loader/template/fixture actually writes) — none log
  anything; treat the country pack as the source of truth and check it in
  CI, same spirit as this skill's existing "verify against the pinned ref"
  rule for widgets.
- A register tab's `tab_label` must be `^[a-z][a-z0-9_]*$` with a matching
  `registry_languages.domain_translation` entry — a human-readable label
  seeds and renders fine *once*, then fails on the next cache read with
  `SYS-ERR-001 - UNEXPECTED_ERROR` (same rule already captured above under
  sections/tabs). Intake-form tabs have no such rule.

**Check-in conventions specific to this repo:** `scripts/bump-rp-version.sh -n`
previews platform-pin drift (`BASE_IMAGE_VERSION` across every Dockerfile
plus the Helm chart dependency); CI enforcement is
`.github/workflows/checks.yml` + `ci/validation/check_prod_pin.sh` — **this
repo uses GitHub Actions, not GitLab CI** (the public docs' CI examples are
GitLab-flavored; don't follow those literally here). `checks.yml` runs a
metadata-consistency-flavored pytest subset
(`test_sample_sections_in_seed.py`, `test_sample_required_fields.py`, etc.)
as this repo's equivalent of the docs' generic `test_metadata_consistency.py`.

## 12. The Gotcha (veteran insight)

**Reconciliation, not disbursement, is where G2P systems fail in production.**
Money leaves the system asynchronously and the rail's success callback can be
delayed, duplicated, out of order, or lost. If your status model assumes the
"SENT" and "RECONCILED" transitions arrive exactly once and in order, you will
either double-pay or strand beneficiaries in limbo. Design the reconciliation
consumer to be idempotent, to tolerate callbacks arriving before the send record
is committed (race), and to have a timeout-driven reconciliation sweep for
instructions that never got a terminal callback. Build the "what did we actually
pay?" ledger query on day one — auditors and finance will ask for it, and it is
painful to retrofit once volume is real.
