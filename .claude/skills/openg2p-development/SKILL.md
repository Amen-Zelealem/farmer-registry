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

## 8. The Gotcha (veteran insight)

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
