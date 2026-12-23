# Building a register: a developer's guide to this extension

This is the practical guide for extending `farmer-extension` — adding a new
register or table, wiring up its UI (widgets, sections, tabs), adding
validation, and checking the work in. It complements the
[domain package overview](farmer-extension.md) (which lists the registers
that already exist) and the
[repository layout guide](repository-layout.md) (which explains ownership
outside the extension package).

It is written against this repo's *actual* code, including a couple of
places where this repo deliberately diverges from the generic
["building a registry" reference pattern](https://docs.openg2p.org/products/registry/registry/developer-zone/building-a-registry)
published by OpenG2P. Where that's the case, it says so explicitly — follow
this repo's pattern, not the generic one, when the two disagree.

## Contents

1. [Registries, registers, tables and linking](#1-registries-registers-tables-and-linking)
2. [Using widgets](#2-using-widgets)
3. [Sections and tabs](#3-sections-and-tabs)
4. [Field-level validation and required vs. optional](#4-field-level-validation-and-required-vs-optional)
5. [Checking changes in](#5-checking-changes-in)
6. [Folder-by-folder guide to `farmer-extension/`](#6-folder-by-folder-guide-to-farmer-extension)
7. [Checklist: contracts that fail silently](#7-checklist-contracts-that-fail-silently)

---

## 1. Registries, registers, tables and linking

One **Registry** (this deployment) holds many **Registers**. Every dataset
is classified in `g2p_register_definitions.register_purpose`:

| Kind | Meaning | Gets a functional ID? | Examples here |
|---|---|---|---|
| `REGISTER` | Top-level entity staff search and raise change requests against | Yes, if `functional_id_generation_required = TRUE` | `Farmer`, `Household` |
| `TABLE` | Repeating child data, always linked to a parent register; no independent approval workflow | No | `Land`, `Crop`, `Livestock`, `FarmInputs`, `MembershipDetails`, `HouseholdMember` |
| `PROGRAM_REGISTER` | Applications for a benefit program within a date range | Typically an Application ID | not used in this repo |
| `CORE_TABLE` | Uses the platform's own ORM (e.g. `Score`) | No | score tables |

Linking is two plain columns, not a join table:

- `master_register_id` (on the register *definition* row) declares which
  register a `TABLE` belongs to.
- `link_internal_record_id` (on the row itself) is the actual parent
  pointer — e.g. a `Land` row's `link_internal_record_id` is its owning
  `Farmer`'s `internal_record_id`.
- `link_foundational_id` is the alternative when there's no parent register
  at all (link straight to a national ID system).

See [`farmer-extension.md`](farmer-extension.md) for the current register/table
list and their parent relationships.

### Adding a new register or table

Follow these steps in order. **Step 6 is this repo's own pattern, not the
generic reference-extension pattern** — see the callout below.

1. Pick a CamelCase mnemonic (e.g. `Cooperative`) and freeze a UUID for it.
   This is hard to change later — it becomes a class-name suffix and the
   DCI `reg_type`.
2. Decide `register_purpose` and, if `TABLE`, its `master_register_id`.
3. Add three SQLAlchemy model classes — live, `history`, and `intake_form`
   — under `src/openg2p_registry_farmer_extension/register_domain/models/<name>.py`.
   **Build all three from one shared column mixin.** Every existing model
   file (`land.py`, `crop.py`, `livestock.py`, ...) does this so a column
   can never drift between the three tables — a column added to only one
   of them makes approval fail when it copies the record to history.
4. Add the matching Pydantic schema under `register_domain/schemas/<name>.py`.
5. Add `G2PRegisterDomainService<Mnemonic>` under
   `register_domain/services/g2p_register_domain_service_<name>.py`,
   implementing at minimum:
   - `validate_domain_attributes` — business rules before intake save or
     change-request create
   - `construct_record_name` — the display name for live/change-request rows
   - `construct_search_text` — the full-text search string

   Both `construct_*` methods are **synchronous and cannot query other
   registers**.

6. **Register it in `app.py` — not in a `factory/` module.** The generic
   OpenG2P reference pattern resolves a mnemonic to its classes dynamically
   via `importlib` in a `register_domain/factory/g2p_register_domain_factory.py`.
   **This repo doesn't have that file at all.** Instead,
   `src/openg2p_registry_farmer_extension/app.py` hardcodes each register's
   `(register, history, intake)` triple in the `FARMER_REGISTERS` /
   `OAN_REGISTERS` tuples, and `Initializer.initialize()` instantiates each
   domain service directly (`G2PRegisterDomainServiceFarmer()`, etc.). Add
   your new register's triple there and instantiate its service alongside
   the existing ones — don't go looking for a factory file that isn't in
   this codebase.
7. Add seed rows in this order under
   `src/openg2p_registry_farmer_extension/meta_data/register-metadata/`:
   1. `g2p_register_definitions.sql`
   2. `g2p_register_sections.sql`
   3. `g2p_register_schemas.sql`
   4. `g2p_register_ui_tabs.sql`
   5. `g2p_register_ui_tab_sections.sql`
   6. the matching `g2p_intake_form_*` files
8. If the register mints functional IDs, add a branch to
   `register_domain/id_generator/g2p_id_generator_service.py` and a pool in
   the Helm chart under
   `registry.idgenerator.idGenerator.appConfig.idTypes.<mnemonic-lowercase>`
   (the key must be the lowercased mnemonic).

> **Why no `factory/` module here, and why it matters if you add one
> anyway:** `src/openg2p_registry_farmer_extension/__init__.py` installs a
> custom `MetaPathFinder` (`_PlatformAliasFinder`) specifically because the
> generic alias-import pattern has an undocumented bug: the platform
> aliases this package into `sys.modules["openg2p_registry_extensions"]`,
> and importing a submodule by that alias path when it has no `sys.modules`
> entry makes Python **execute the module file a second time** — which
> redeclares the SQLAlchemy tables on the shared `MetaData` and raises
> `Table 'g2p_register_farmers' is already defined for this MetaData
> instance`. The finder in `__init__.py` resolves any
> `openg2p_registry_extensions.*` import back to the already-loaded real
> module object instead of re-executing it. If you ever reintroduce a
> dynamic-import factory and see that error again, this is why — don't
> remove the finder chasing the bug somewhere else.

---

## 2. Using widgets

Registry UIs (`ui/staff-ui`, `ui/agent-ui`) render forms from the
`section_ui_schema` JSON on each `g2p_register_sections` row, using the
`@openg2p/registry-widgets` library — nothing about a form is hand-coded.

### The widget catalog actually available here

The public OpenG2P docs list 22 built-in widgets, but **this repo pins
`registry-platform` branch `1.2`** (`ui/staff-ui/deps.json`, matching the
backend image tag in `docker/celery/Dockerfile`'s `BASE_IMAGE_VERSION`).
That pinned branch actually ships **24 widgets** — the documented 22, plus
two undocumented ones:

- `text`, `textarea`, `number`, `phone`, `date`, `datetime`, `file`,
  `select`, `multi-select`, `radio`, `checkbox`, `boolean`, `geo-hierarchy`
- `register-lookup`, `parent-lookup`
- `display`, `profile`, `header-section`, `scores-display`
- `table`, `dialog-table`
- `id-authentication`
- `financial-address-details`, `bank-branch` *(undocumented — both names
  share one component; which UI mode it shows — a cascading India-style
  IFSC bank/branch picker, or a free-text JSON textarea — is decided at
  runtime by a `FINANCIAL_ADDRESS_TYPE` attribute lookup, not by the widget
  name)*

Before relying on a widget not in this list — or on exact behavior — check
the live branch rather than only the public docs, since this is a moving
branch pin, not an immutable tag.

### Config shape

Every widget config requires `widget` and `widget-id`, plus commonly:
`widget-type` (`input`|`layout`|`table`|`group`), `widget-label`,
`widget-data-path` (a string for most widgets; an object of
logical-key → store-path for multi-field widgets like `profile`,
`header-section`, `geo-hierarchy`, `id-authentication`),
`widget-required`, `widget-readonly`, `widget-data-validation`,
`widget-data-format`, `widget-data-source`, `widget-data-options`,
`widget-cascade`.

### Dropdowns: no dataset files in this extension

Every coded dropdown (`select`, `multi-select`, `radio`) sources from
Master Data, never a hand-maintained list in this repo:

```json
"widget-data-source": {
  "type": "api",
  "method": "POST",
  "service": "attributes",
  "endpoint": "values",
  "params": { "attribute_id": "CROP_COMMODITY" },
  "labelKey": "value_display",
  "valueKey": "value_code"
}
```

If an `attribute_id` doesn't exist in the Master Data country pack, the
dropdown is **silently empty** — no error anywhere. Only genuinely fixed
two-option fields (e.g. a yes/no toggle) should use
`"type": "static"` with literal `options[]`.

### Worked example: `dialog-table` house style

`g2p_register_sections.sql`'s `farmer_crops` section (widget-id
`crops_table`) is the real template to copy for any editable list of
records:

- The table widget's own `widget-data-path` points at the record list
  (`"<section_register_id>.records"`); each column under
  `widget-data-columns` uses **`column-key`**, not `widget-data-path`,
  because a column operates on the row object.
- Conditional columns use `widget-data-options.actions[]`, evaluated
  against sibling columns in the *same row* — e.g. a disease-type
  multi-select that only shows when `is_diseased` is `true`.
- `widget-data-add-label` names the "add row" button;
  `widget-data-operations` (`add`/`edit`/`remove`, booleans) controls which
  actions are available. Use `widget-readonly: true` for a view-only table.

### Calendars

`date`/`datetime` widgets take a `widget-data-format.calendar` key
(`"gregory"`/`"gregorian"`, `"ethiopic"`/`"ethiopian"`, etc.). This **only
changes the picker/display** — the stored value is always plain Gregorian
`YYYY-MM-DD` regardless of calendar shown. Omitting `calendar` defaults to
Gregorian.

### Adding a genuinely new widget type

Only if no existing widget + conditional config can express the field: add
it under `ui/staff-ui/overrides/src/oan/widgets/` and register it in
`register.ts`, following the existing variant-wrapping pattern (most
OAN-specific widgets wrap an upstream widget name behind a
`widget-variant` switch, rather than being a 100% new component) — see
`FarmerPhotoWidget.tsx`, `LandKebeleWidget.tsx`, etc. for the pattern.
Decision order before reaching for a custom widget or a raw file override:
`section_ui_schema` edit → registry theme → language pack →
`widgetRegistry.register(...)` → file override (last resort).

---

## 3. Sections and tabs

Two layers, each with a **Register** (live-record) and **IntakeForm**
(draft) variant, stored independently but sharing the same section content:

- **Section** (`g2p_register_sections`): `section_id`, `register_id`,
  `section_register_id` (usually equals `register_id`; different only
  when the section's data lives in *another* register — then the section
  is display-only and cross-register edits are blocked),
  `is_primary_section` (record can't be created without it),
  `section_mnemonic`, `is_list` (the section holds multiple rows, e.g. a
  farmer's crops), `section_ui_schema` (the widget JSON — see §2),
  `documents_required`, `no_of_verifications_required`, and four
  `cr_auto_approve_for_*` flags per portal/partner.
- **Tab** (`g2p_register_ui_tabs`): `tab_id`, `register_id`, `tab_label`,
  `tab_order`, `is_active`.
- A section is **not** directly attached to a tab — it goes through a
  junction table, `g2p_register_ui_tab_sections` (`tab_id`, `section_id`,
  `section_order`), so the same section can be reused across several tabs.
- Intake forms mirror this with `g2p_intake_form_ui_tabs` /
  `g2p_intake_form_ui_tab_sections`, keyed by `form_id` instead of
  `register_id`, but **reusing the same `section_id`** — a section's
  content is defined once; its tab placement/order can differ between the
  live-record view and the intake form.

### Adding a new tab with existing sections

1. Insert the tab row into `g2p_register_ui_tabs.sql`.
2. Insert one junction row per section into
   `g2p_register_ui_tab_sections.sql`.
3. Repeat for the intake-form equivalents if the tab should also appear
   during intake.

### The one sharp edge: `tab_label`

`tab_label` **must** match `^[a-z][a-z0-9_]*$` (lowercase letters, digits,
underscores only — e.g. `agent_profile_tab`) and must have a matching entry
in `registry_languages.domain_translation`. A human-readable label like
`"Profile"` seeds without error and even renders once — then on the next
read from the platform's tab-metadata cache, opening the record throws
`SYS-ERR-001 - UNEXPECTED_ERROR`. **Intake-form tabs have no such rule** —
only register tabs. `registry_languages` seed files **replace the whole
translation set**, so add new tab translations in that same file (or one
that sorts after it), never a separate file that might run first.

---

## 4. Field-level validation and required vs. optional

Three independent layers — don't conflate them when deciding where a rule
belongs:

| Layer | Where | What it enforces | Enforced by |
|---|---|---|---|
| UI | `section_ui_schema`: `widget-required`, `widget-data-validation` | Blocks the *form* from submitting | Client-side + re-checked against the API's Pydantic schema |
| Section | `g2p_register_sections.is_primary_section` | A whole *section* is mandatory for record creation | Platform, at record-create time |
| Business rule | `G2PRegisterDomainService<Mnemonic>.validate_domain_attributes(...)` | Cross-field / domain rules, before intake save or change-request create | Your Python code — e.g. `register_domain/services/required_fields.py`, `domain_validation_utils.py` |

There is **no per-field "mandatory" flag at the metadata layer** — only
whole sections can be marked mandatory. Most DB columns are nullable with
no default (verified directly on live data — booleans like `is_diseased`,
`is_farmer`, `father_included` etc. are all `boolean`, `is_nullable = YES`,
no column default). **Postgres `NOT NULL` is not how optionality is
enforced in this system** — enforce it in one of the three layers above,
matching how strict the rule actually needs to be:

- Want the form to nudge the user but still allow saving a draft? → UI
  layer only.
- Want the whole section skippable during intake? → `is_primary_section: false`.
- Want it genuinely impossible to approve a change request without it? →
  `validate_domain_attributes`.

---

## 5. Checking changes in

Standard git hygiene applies (commit only when asked, never force-push,
never skip hooks), plus these repo-specific guards:

- **Platform pin lockstep.** `scripts/bump-rp-version.sh -n` previews
  whether the platform pin (`BASE_IMAGE_VERSION` across every Dockerfile
  under `docker/`, and the Helm chart dependency) is still consistent.
  CI enforces this in `.github/workflows/checks.yml` via
  `ci/validation/check_prod_pin.sh`. **This repo uses GitHub Actions, not
  GitLab CI** — if you consult the public OpenG2P docs for CI setup, note
  their examples are GitLab-flavored and don't apply literally here.
- **Metadata-consistency tests.** `.github/workflows/checks.yml` runs a
  focused pytest subset (`test_sample_sections_in_seed.py`,
  `test_sample_required_fields.py`, and others under `test/unit/` and
  `farmer-extension/tests/`) that check seed metadata is internally
  consistent before merge — this repo's equivalent of the generic
  `test_metadata_consistency.py` pattern from the OpenG2P reference docs.
- **Seed SQL must be idempotent.** Every `INSERT` into a `meta_data/*.sql`
  file needs `ON CONFLICT` (see the comment at the top of
  `g2p_register_sections.sql`: "every seed run upserts them"). The seed
  job runs with `ON_ERROR_STOP=0`, so a plain `INSERT` without a conflict
  clause can fail partway through a file **and the Job still exits 0** —
  the next deploy silently has half-applied metadata with no error
  anywhere.
- **Removing** a metadata row additionally needs its id added to
  `farmer-extension/src/openg2p_registry_farmer_extension/data_migrations/22_retired_rows.sql`.

---

## 6. Folder-by-folder guide to `farmer-extension/`

```
farmer-extension/
├── pyproject.toml          # name: openg2p-registry-farmer-extension — own
│                            #   name, NOT aliased onto openg2p_registry_extensions
├── README.md                # REQUIRED — pyproject declares readme = "README.md";
│                            #   a missing file fails the Docker BUILD (not
│                            #   runtime) with "metadata-generation-failed"
├── docs/                    # this extension's own docs (e.g. intake-validation.md)
├── tests/                   # farmer-extension's own pytest suite
└── src/openg2p_registry_farmer_extension/
    ├── __init__.py          # version + __variant__="farmer" + the
    │                        #   _PlatformAliasFinder meta-path finder (§1)
    ├── app.py               # Initializer: migrate_database(), initialize(),
    │                        #   the hardcoded FARMER_REGISTERS/OAN_REGISTERS
    │                        #   tuples (§1) — this is where a new register
    │                        #   gets wired in
    ├── config.py             # extension Settings
    ├── register_domain/      # the domain model — REQUIRED
    │   ├── models/             # one file per register: live + history +
    │   │                        #   intake ORM classes, built on a shared mixin
    │   ├── schemas/             # Pydantic mirrors of the models
    │   ├── services/            # G2PRegisterDomainService<Mnemonic> classes,
    │   │                        #   plus shared business logic:
    │   │                        #   required_fields.py, derivations.py,
    │   │                        #   land_link_validation.py, domain_bounds.py, ...
    │   ├── id_generator/        # functional-ID generation per minting register
    │   └── codelists.py, fields.py, name_rules.py, record_names.py,
    │       derived.py, ethiopian_calendar.py   # shared OAN-specific helpers
    ├── meta_data/             # seed SQL, applied in sorted path order — REQUIRED
    │   ├── register-metadata/        # register/section/schema/tab definitions
    │   │                              #   — start here when adding a register (§1)
    │   ├── registry-configurations/  # languages (tab_label translations live
    │   │                              #   here — §3), themes
    │   ├── data-models/
    │   ├── data-scopes/              # consent scope catalogue
    │   ├── registry-inbound-message-rules/   # partner-ingest classification patterns
    │   └── registry-outbound-messages-templates/
    ├── awe_meta_data/         # approval policy/stage/approver seed — applied
    │                          #   to the AWE database, NOT the registry DB
    ├── templates/             # Jinja: *_to_dci.json.j2 / dci_to_*.json.j2
    │                          #   (ingest/outgest partner message mapping)
    ├── ingestion_pipeline/
    │   └── enricher_services/  # optional derived-field enrichers for inbound records
    ├── score_compute/services/ # G2PScoreComputeService implementations
    ├── odk/                    # this repo's ODK Collect integration
    │                          #   (transform.py, form templates) — not part
    │                          #   of the generic OpenG2P extension anatomy
    ├── data_migrations/        # this repo's own one-time/idempotent SQL
    │                          #   migrations, run by run_data_migrations()
    │                          #   in app.py, each in its own transaction,
    │                          #   failures logged and skipped (not fatal)
    └── awe_proxy.py, land_validate.py, household_roster_head.py,
        history_change_request_source.py, history_without_change_request.py,
        nidp_lookup.py, nrlais_client.py, fayda_recheck.py, land_lookup.py,
        land_recheck.py, farmer_notice_publish.py, fr_id_republish.py,
        import_file_upload.py, runtime.py, worker.py, schema_compat.py
                                   # top-level modules, each exposing an
                                   # install() hook wired up individually in
                                   # app.py's Initializer.initialize()
```

---

## 7. Checklist: contracts that fail silently

Nothing below type-checks across files. A mismatch produces **no exception
anywhere** — just a blank field, an empty dropdown, or an HTTP 200 response
with missing data. Check these explicitly before merging anything that
touches metadata, templates, or models:

- [ ] A field name used in the ORM model, `section_ui_schema`'s
      `widget-data-path`/`column-key`, a Jinja template key, and
      `docker/db-seed/reporting_views.sql` are **all identical**. Any one
      drifting silently blanks the field — no error.
- [ ] Child-register keys in outbound payloads follow
      `snake_case(mnemonic)` — CamelCase split + lowercased only, **never
      pluralized**. (`AssistiveTechnology` → `assistive_technology`, not
      `_ies`/`_s`.) A template reading the plural key iterates nothing,
      HTTP 200.
- [ ] Inbound template keys equal the target section's `section_mnemonic`
      (except the master register's own fields, which are bare column
      names). An unmatched key is dropped silently — demographics load,
      detail tables stay empty.
- [ ] Consent scope IDs (`<controller>.<name>`) used in outbound templates
      actually exist in the scope catalogue. A scope not in the catalogue
      grants nothing — every field renders null, partner still gets
      HTTP 200.
- [ ] Any row written by raw SQL (a migration, a loader) explicitly sets
      `search_text`/`record_name` and, for `G2PGeo`-based models,
      `geo_lowest_level_value_id` + `geo_code_hierarchy_json`. These are
      normally built by ORM `before_insert`/`before_update` listeners,
      which **do not fire for raw SQL** — a row missing them is
      permanently unfindable via DCI search and invisible on every map.
- [ ] Every `INSERT` in new/changed seed SQL has `ON CONFLICT`. Seed runs
      with `ON_ERROR_STOP=0`: one failing statement aborts the rest of that
      file, but the Job still exits 0.
- [ ] Every `attribute_id` referenced in a dropdown's `widget-data-source`
      actually exists in the Master Data country pack currently loaded in
      this environment.
- [ ] Any new `tab_label` matches `^[a-z][a-z0-9_]*$` and has a
      `registry_languages.domain_translation` entry in the **same seed
      file** (or one sorting after it) as any other translation changes.

