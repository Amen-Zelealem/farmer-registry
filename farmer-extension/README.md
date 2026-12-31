# Farmer extension

`openg2p_registry_farmer_extension`, laid out as OpenG2P's registry extension
documentation describes: the registry images are the platform images with this
package installed, selected with
`REGISTRY_EXTENSION_MODULE=openg2p_registry_farmer_extension`.

The package owns the Farmer Registry domain: models, schemas, services, migration,
ingestion, metadata and templates. It uses the OpenG2P platform directly;
no separate Farmer extension is installed. The original Farmer model and service
behavior was adapted from OpenG2P/farmer-registry at `19597f7c` (MPL-2.0).
`__init__.py` keeps the platform's `openg2p_registry_extensions.*` aliases pointed
at the same module objects to avoid declaring tables twice.

| Path | Holds |
|---|---|
| `register_domain/fields.py` | the OAN columns on the farmer registers, declared once |
| `register_domain/models/`, `schemas/` | append those columns to the farmer models and schemas; the FarmerPhone register (`farmer_phone.py`) |
| `register_domain/derived.py` | the values derived rather than typed (land totals in hectares, location names, Ethiopian calendar dates, phone numbers, the farmer's search text), with no framework imports |
| `register_domain/ethiopian_calendar.py` | Gregorian and Ethiopian calendar conversion |
| `register_domain/services/` | the farmer domain services, each extended with the derived values (`derivations.py`) and the section widgets' value rules (`widget_rules.py`); the FarmerPhone service |
| `app.py` | the platform initializer and Farmer Registry database migrations, including `data_migrations/*.sql` |
| `meta_data/`, `awe_meta_data/`, `templates/` | the Farmer seed content, in OpenG2P's folders, and OAN's templates (`farmer_dci_search_response.j2` is upstream's DCI template plus OAN's `farmer_reference` block) |
| `reporting/` | reporting views and geographic-level sync |
| `tests/` | `uv run --no-project --with pytest pytest farmer-extension/tests` |

Images are built FROM the registry platform images (`docker/<component>/Dockerfile`).
The staff UI image is upstream's staff UI build, from the commit of the published image,
with `ui/staff-ui/overrides/` copied on top (`docker/staff-ui/Dockerfile`).

## Staff UI widgets

`ui/staff-ui/overrides/src/oan/widgets/` holds OAN's widgets, registered from
the one overridden upstream file, `src/shared/widgets/RegistryWidgetProvider.tsx`
(a single added import).

The farmer photo (`FarmerPhotoWidget.tsx`) has one picker (a phone offers its
camera or its gallery for an image input), previews the photo, and scales it
down before upload. The widget
package uploads a section's photo into `record_image_document_id` only for
widgets of type `header-section`, so the photo section declares that type with
`"widget-variant": "oan-farmer-photo"`, and the OAN registration renders the
OAN widget for that variant and upstream's header for everything else.

## Farmer attributes

Following OpenG2P's review of the previous registry:

- Identifiers are attributes of the farmer, not a table or a section: the Fayda
  ID is the 16-digit FAN, held in upstream's `foundational_id`, beside `rid`,
  the Gen 1 `psut` in Identity, and `odk_farmer_id`, `pula_id` and `odk_member_id` in Import Information.
  The 12-digit FIN is kept in `fin` for migrated data only: Ethiopia follows the
  FAN, and `fin` is on no screen. The Fayda ID is typed on the intake form and
  verified on the record with the platform's `id-authentication` widget (see
  [Fayda verification](#fayda-verification-of-the-record)). Offline ODK identity
  evidence follows the separate unverified intake approval path. A household
  member's ODK Member ID is `odk_member_id`.
- Location stays on the farmer tab.
- The farmer's `search_text` holds only what a user types to find a farmer: its
  ids and its names in each language (`derived.FARMER_SEARCH_FIELDS`).
- Staff enter dates on the registry's own date widget in the Gregorian calendar;
  the stored value is the Gregorian date (ODK forms do the same). Each register lists the dates that keep an
  Ethiopian calendar twin (`ethiopic_dates` in `services/derivations.py`), and
  the domain service derives the twin on every way in: birth dates, planting
  dates and livestock count dates.
- The household link and household-head field use the native intake context and
  registered OAN service. Additional household Farmer repeat registration is a
  known acceptance gap; see [the candidate status](../docs/refactor-candidate.md).

Derived and never typed: the land totals and land ownership, a land's area in
hectares and whether its certificate is on file, the region to kebele names,
the `*_ec` dates, the farmer's phone list (from the phone rows), and the
enumerator details. A household's head is never derived from a farmer: it
changes only through a change request on the household. The enumerator name and date come from
the submission. The position comes from the enumerator's device, if the browser
allows it. They are shown on the read-only Enumerator tab.

## Farmer data for Crop and Livestock

Crop and Livestock keep a reference to each farmer they use. The Farmer
registry is the source (`meta_data/registry-outbound-messages-templates/`, templates in
`templates/`):

| What | How |
|---|---|
| Lookup | the signed, consent-checked DCI search on the partner API. Its response is the farmer extension's own template plus a `farmer_reference` block: every Farmer-tab field except the Fayda verification, the documents and the staff who created or approved the record (identity and other IDs, names in English and the farmer's own language, personal, socio-economic and health details, all phone numbers, email, address, map pin and location), and the photo as its bytes with a SHA-256 (`register_domain/services/dci_photo.py`). Its approval time is the latest approval of the farmer or of one of its phone numbers. `templates/farmer_dci_search_response.j2` is upstream's template unchanged with the block as its last object; `test/unit/test_dci_search_response.py` fails when upstream's template changes until it is copied in again. A Consent Manager policy with scope `farmer_reference` releases that block only; `meta_data/data-scopes/farmer_reference.json` lists its fields |
| Search keys | a partner (Crop, Livestock, or a system outside OpenG2P) finds a farmer by any ID it has: `FARMER_ID` or `FID` (Farmer ID, `functional_record_id`, `FR-` plus 10 digits, every farmer has one), `UIN` / `FAN` (Fayda ID, `foundational_id`, optional; the type name `FIN` reads the same column, not `fin`) or `RID` (Fayda registration ID, `rid`, optional), as an `idtype-value` query or an `expression` (`$or` for "any of these IDs"). The types are set in the Helm values (`REGISTRY_PARTNER_API_DCI_ID_TYPE_COLUMNS`, `..._DCI_ALLOWED_SEARCH_FIELDS`), not left to the platform defaults. The record's `identifier` lists send each ID the person has under the same type, so a receiver can search again with any of them; the farmer's Farmer ID is sent as `FARMER_ID` (OpenG2P's G2P-5719) and a household member's own ID as `FID`; a farmer without a Fayda ID is never sent with the Farmer ID labelled `UIN` (`test/unit/test_dci_identifiers.py`) |
| Change notice | outgestion publishes `farmer-registry.farmer-profile.changed.v1` (event id, farmer id, FAN and FIN when the farmer has them; no personal details) to the WebSub topic of the same name (Kafka `farmer_registry_farmer_profile_changed_v1`) on every approved farmer change; receivers fetch the details through the lookup |
| Seed | `LOAD_TEMPLATES=true` uploads both templates (`farmer_dci_search_response.j2`, `farmer_registry_farmer_profile_changed_v1.j2`); the Farmer register's `outgest_applicable` is on |

Per deployment, outside this repository:
- the partner API's response signing key;
- Partner Management partners with their public keys;
- the Consent Manager partner policies (purpose `farmer-reference`, scope `farmer_reference`);
- the Celery outgestion worker and beat with the WebSub base URL.

## Staff UI widget types

Besides the farmer photo, `ui/staff-ui/overrides/src/oan/widgets/` registers:

| Widget | Does |
|---|---|
| `oan-file-cell` | a file in a table cell, such as a land certificate: the table hides labels in its cells, and upstream's file widget is one |
| `oan-geo-point` | an OpenStreetMap map to pin a place, as ODK's map question does; saves latitude, longitude and altitude (device altitude, or the ground elevation at the pin from `elevationUrl`), and fills the location hierarchy from the pin |
| `oan-enumerator-position` | renders nothing; records the device's position once, if allowed |
| `oan-age-from-birth-date` | renders nothing; fills the estimated age in completed years when the birth date is picked or changed (the widget library has no calculated fields, and upstream disables the age once there is a birth date) |
| `oan-ethiopian-twin` | a date's Ethiopian calendar field; follows the date named by `widget-gregorian-field` as it is picked |
| `file` with `"widget-variant": "oan-documents"` | a documents category with several files: the first of the category's file widgets lists them all; the others (`oan-document-slot`) render nothing |

The map needs its tile and elevation hosts in the staff UI's CSP (`CSP_SRC_IMG`,
`CSP_SRC_CONNECT`). The elevation lookup sends the pin's coordinates to that
service; leave `elevationUrl` out of the section to keep them in.

### Location from the map

The farmer location map is kept to Ethiopia, and the pin fills Region, Zone and
Woreda; the address lines are typed. The polygons are Master Data's, which seeds
them with the hierarchy from the country pack (ETH-OAN `boundaries/`, OCHA
COD-AB, in the openg2p-data fork), so every OAN registry and dashboard has one
map with the same ids as its location fields. The staff UI reads them through
`/api/master-data/geo-boundary?level=woreda` (an override route for Master
Data's `/catalogue/get_geo_boundary`). The woreda under the pin gives a P-code;
its region and zone are read from Master Data, never from the polygon, so a
woreda moved to a new zone gets the new one. The geo hierarchy widget then
shows the chain and asks for the kebele, which has no polygons. A woreda without
a polygon (new since 2021) is chosen from the lists.

Master Data serves boundaries from its catalogue, which published images have
from `0.0.0-develop.118`; on an older Master Data the route answers 404, the pin
still saves its coordinates, and the location is chosen from the lists.

### Documents

Six categories, each with the kind of document and up to five files; all are
optional (`register-metadata/g2p_register_sections.sql`). The staff UI stores one
file per file widget label, so a category is five upstream file widgets
(`<category>_1` .. `_5`) shown as one list. A new file goes to the first free
slot; a saved document keeps its slot, since it is stored under that label.

### Fayda verification of the record

The farmer's Fayda ID (the 16-digit FAN) is typed on the
intake form (`foundational_id`, shown when the farmer has a national ID);
approval is the control, as for every other value. The record is then verified
with the platform's own `id-authentication` widget, in the *Fayda verification*
section of the farmer tab (`register-metadata/g2p_register_sections.sql`): it starts core's
registrant authentication for the record (`authenticate_registrant`, provider
`esignet`), opens the eSignet sign-in, and core completes it on
`/registrant-auth/callback`: it checks that the person who signed in has the
record's Fayda ID (the eSignet `individual_id`), keeps the `g2p_registrant_authentications`
row, and writes the outcome on the record. Core writes that outcome only for a
register whose model carries its `G2PRegisterAuthentication` mixin, so OAN's
Farmer model does (`register_domain/models`): `last_authentication_status`,
`last_authenticated_at`, `authentication_expiry_at`, which the widget shows and
the name, gender, birth date and Fayda ID widgets lock on `SUCCESS`
(`register-metadata/g2p_register_sections.sql`). Nothing of this is OAN code: the widget, the
endpoints and the checks are the platform's.

**Deployment.** The Farmer register has `requires_registrant_authentication`
(`register-metadata/g2p_register_definitions.sql`). The eSignet provider row (adapter `esignet`,
`oauth_callback_url` = the staff API's `/registrant-auth/callback`, client id,
PEM private key, `provider_config` with issuer, audiences and the claims) and
the matching eSignet client are deployment data, provisioned by the chart's
`registrantAuth` hook (oan-helm, `docs/registry-esignet-onboarding.md`), never
seed data. With `private_key_jwt` the key must be the PEM text, not DER. The
adapter must be `esignet`, not `default_oidc`: only the eSignet adapter reads
userinfo and compares `individual_id` with the Fayda ID. Core keeps the sign-in
transactions in Redis, so the staff API needs
`REGISTRY_CORE_REGISTRANT_AUTH_REDIS_URL`.

The pinned platform (`1.2.2-rc.625`) calls `get_async_session_maker` in the
registrant authentication service without importing it;
`register_domain/services/registrant_auth_compat.py` gives the module that name
until a platform image does (a no-op then).

## Metadata layer

The definitions are rows, written once, as they are shown:

| File (`meta_data/`) | Holds |
|---|---|
| `register-metadata/g2p_register_sections.sql` | every section: its widgets, columns, rules and layout |
| `register-metadata/g2p_register_ui_tabs.sql`, `g2p_register_ui_tab_sections.sql` | the tabs of a record and what each shows |
| `register-metadata/g2p_intake_form_*.sql` | the intake forms, their tabs and sections |
| `register-metadata/g2p_register_definitions.sql`, `g2p_register_schemas.sql` | the registers, their list filters, result columns and duplicate check |
| `registry-configurations/registry_languages.sql` | screen text |

To change a form, edit the row. Every seed run upserts it, so the edit reaches existing databases.
The normal and the migration intake forms list their sections separately; a section added to one
is added to the other (`test/unit/test_seed_layout.py`).

The other folders are OpenG2P's too: `data-models/`, `registry-inbound-message-rules/`,
`registry-outbound-messages-templates/` (partner integrations) and `awe-integration/` (approval policy
bindings). The seed runs every file in path order.

Two things are not rows and live outside `meta_data/`:

| Where | Holds |
|---|---|
| `data_migrations/*.sql` | changes to what earlier releases stored. The staff API runs them, in name order, when it starts (`app.py`, `run_data_migrations`); each is safe to run again |
| `ci/validation/seed_checks/*.sql` | checks on the seeded result: CI runs all of them after its seed replay, and a deploy runs `90_checks.sql` against the upgraded database |

To remove a row, delete it from its file and add its id to `data_migrations/22_retired_rows.sql`.

OAN's ids name what a row holds or does, without an `oan_` prefix:

| Row | Id |
|---|---|
| section | the farmer's data it holds, which is also its mnemonic and its UI `section-id`: `farmer_identity`, `farmer_personal_details` (the names, language, gender, birth date, age, marital status and education), `farmer_identity_verification`, `farmer_socio_economic_health`, `farmer_location`, `farmer_photo`, `farmer_phones`, `farmer_email` (the one email address, beside the phones; the `email` column, which `derived.sync_email` keeps in step with core's `emails` list), `farmer_documents`, `farmer_household_lookup`, `household_information`, `farmer_membership`, `farmer_lands`, `farmer_land_summary`, `farmer_crops`, `farmer_livestock`, `farmer_farm_inputs` (and `*_intake` for the intake form's table sections), `farmer_enumerator` |
| tab | `farmer_tab_enumerator` |
| attachment | `<tab_id>__<section_id>` on a register tab, `farmer_intake__<section_id>` and `household_intake__<section_id>` on the intake forms |
| ODK ingestion | data model `odk_to_farmer_intake` (mnemonic `ODK_TO_FARMER_INTAKE`, which the connector sends), key path `odk_to_farmer_intake_key_path`, pattern `odk_to_farmer_intake_pattern` with the enricher `OdkToFarmerIntakeEnricher`, template `odk_to_farmer_intake_template` and its document `odk_to_farmer_intake_document` (`templates/odk_to_farmer_intake.j2`) |
| outgestion | `farmer_dci_search_response_document` (`farmer_dci_search_response.j2`, the farmer template with OAN's block as its last object; upstream's `OUT-TMPL-1` points at it), `farmer_registry_farmer_profile_changed_v1_template`, `farmer_registry_farmer_profile_changed_v1_document` (`templates/farmer_registry_farmer_profile_changed_v1.j2`), `farmer_registry_farmer_profile_changed_v1_topic`; the data model `FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1`, the event type and the topic name are what the subscribers use. The earlier `farmer_reference_changed_v1_*` rows stay as history; the seed deactivates their topic |

The staff UI's own labels are `farmer_photo_*`, `geo_point_*` and `documents_*`;
the server's messages are `rule_*`, `upstream_*`, `form_*`, `fayda_fin_*` and
`household_*`.

Upstream section rows are never changed. Every choice list (body condition,
production type, commodities, languages, the kinds of document, phone number
type, finance access) comes from the country pack in Master Data
(`widget-data-source` of type `api`, service `attributes`); the only static
options are yes/no. `90_checks.sql` and `ci/validation/check_native_metadata.py`
fail if a list is written in the registry.

## Migration from the previous registries

Every field of the previous registries (Gen1 `g2p_ati`, and the legacy OAN (Gen1) farmer
registry) has a Gen2 column, so a migration keeps everything. Most keep their
name; these map:

| Previous field | Gen2 |
|---|---|
| `given_name`, `family_name`, `gf_name_eng` | `first_name`, `middle_name`, `last_name` |
| Gen1 `first_name_amh`, `family_name_amh`, `gf_name_amh` | `first_name_local`, `middle_name_local`, `last_name_local`, with `language_spoken` = `Amharic` |
| legacy OAN (Gen1) `*_om` (Afaan Oromo) | `*_local`, with `language_spoken` = `Afaan Oromoo` |
| `birthdate_ec`, `collected_ec`, `expiry_date_ec` | derived again from the Gregorian date (`*_ec`) |
| `age` | `estimated_age` |
| `is_disabled` | `disabled` |
| `martial_status`, `education` | `marital_status`, `education_level` |
| `hh_is_household_head`, `hh_income_type` | `is_household_head`, `source_of_income` |
| `size_of_family`, `number_of_children_in_family`, `number_of_males_in_family`, `number_of_females_in_family`, `other_family_member_own_land`, `other_farmer_in_hh` | household `size_of_group`, `number_of_children`, `number_of_male_members`, `number_of_female_members`, `other_land_owner`, `other_farmer_in_household` |
| `do_you_use_*`, `amount_*_utilized`, `crop_water_sources`, `livestock_water_sources`, `access_to_machinery`, `type_of_machinery`, `irrigation_types`, `has_finance_access`, `finance_accesses` | farm inputs `*_use`, `amount_*_utilized`, `water_source`, `livestock_water_source`, `access_to_machinery`, `machinery_type`, `irrigation_type`, `access_to_finance`, `finance_access_type` |
| cooperative and cluster fields | membership details |
| land `total_land_area`, `land_certificate`, `certficate_provided`, `ownership_type` | land `land_size` (unit `HECTARE`), `certificate_storage_id`, `certificate_provided`, `land_ownership_type` |
| crop `crop`, `collected_gc`, `illness_type` | crop `commodity`, `planted_date`, `disease_type` |
| livestock `number_of_livestock`, `collected_gc`, `illness_type` | livestock `head_count`, `collected_date`, `disease_type` |
| reg ids (Fayda FAN and FIN, RID, ODK farmer and member ack ids) | `foundational_id`, `fin`, `rid`, `odk_farmer_id`, `odk_member_id` |
| `farmer_id`, `rejection_reason`, `state`, `rec_import_source`, `odk_instance_id` | `functional_record_id`, `record_status_reason`, `legacy_state`, `import_source`, `odk_instance_id` |
| legacy OAN (Gen1) `father_*_name`, `is_duplicated`, member `certificate_*`, `woreda_level_value_id` | the same names; `woreda_level_value_id` is in `geo_code_hierarchy_json` |

A previous id's expiry date and status have no column: the identifiers are
attributes of the farmer, as OpenG2P advised, not rows of an id table.

## Validation on the server

Core applies coded-value checks itself (`REGISTRY_CORE_VALIDATE_ATTRIBUTE_VALUES`).
The widgets' `widget-data-validation` rules (pattern, length, range) are applied
by every register's domain service after the farmer checks, read from the same
section metadata (cached for five minutes), so a rule is written once.
Whether a field is required stays with the UI and with the domain code.

When a farmer's intake form is finalized, its household is checked as a whole
(`services/household_intake.py`), since a section save sees one section only:
the farmer either joins a household picked in the household lookup or brings a
new one entered on the same form, never both and never neither, and a new
household's members must pass the farmer extension's own roster rules (members
entered, one head, relationship for the others, counts matching the household).
It runs ahead of the farmer extension's finalize, which checks a household's
own intake form the same way.

A farmer answering Yes to Household Head never changes a household. A new
household on the form takes the farmer as its head (filled in before approval,
so the approver sees it); a registered household must already name the farmer
as its head, with no other farmer of it marked head, both at submit and when a
farmer change request is approved. The message names the change request to
raise first.

## Data migrations

`data_migrations/17_multi_choice.sql` and `data_migrations/21_renamed_section_data.sql` rewrite
rows in the register, history and intake tables that earlier seeds wrote. They are data
migrations, not configuration: retire them once every environment has applied them.

`data_migrations/27_compact_ids.sql` is one too: it takes whitespace out of stored Fayda IDs
(`foundational_id`) and Fayda registration IDs (`rid`) on the farmer and household-member register and
intake rows, because partners find a farmer by an exact match on them, and every channel now stores them
without whitespace. It then reports (a NOTICE, never an error) the Fayda IDs and RIDs more
than one non-archived farmer holds: new saves refuse a shared ID, existing ones are for the registry team
to resolve.

`data_migrations/87_zz_codelist_codes.sql` is one too: the ETH-OAN pack renamed the codes of the
lists in `register_domain/codelists.py` (`CAN_READ_AND_WRITE` is `read_write`, `SOI_CROP_PRODUCTION` is
`crop`, `MALE` is `Male`, ...), and it moves stored rows, change request payloads and the codes' display
text to the new codes. The ODK transform, the file import and the form metadata use the new codes; the
ODK transform and the DCI templates still read the old ones.

The server keeps no copy of a Master Data list. Every coded field (education level, source of income,
land ownership, relationship to the head, ...) is checked against the Master Data list its form widget
offers (`register_domain/services/coded_values.py`, `CHOICES_BY_REGISTER`), so a code Master Data adds is
accepted with no code change. When Master Data cannot be read a save still goes through unchecked, and
Submit waits until the codes can be checked. A few codes the rules depend on stay named in the code
(`Head`, `owner`/`tenant`/`hybrid`, `livestock_farming`/`mixed_farming`, `other`): renaming one of
those in Master Data needs a code change and a data migration.

## Partner updates approved by AWE

An update to a registered farmer from NRLAIS or the NIDP dedup service is a change request that
AWE approves itself, so it is kept in AWE's history with no officer task. `awe_change_source.py`
adds `change_source` to the request's context from what the registry set on the change request,
and `awe_meta_data/61_partner_auto_approve.sql` skips every stage of the farmer change-request
policy for:

| `change_source` | Set for | Sections |
|---|---|---|
| `NRLAIS` | the land service's messages, and **Validate** on a land | `farmer_lands` |
| `NIDP` | the dedup service's Fayda results | `farmer_personal_details`, `farmer_identity`, `farmer_header`, `farmer_photo` |

AWE approves the request (`all_stages_skipped`) and calls the registry back, which approves the
change request. Any other change, staff changes included, goes to the officers. A farmer still on
a draft or pending form is updated on the form, whose own approval covers it.

## Seed data lives in openg2p-data

The db-seed image carries configuration only. The OAN theme (palette, background images,
logo) and the sample data are checked out from OAN `openg2p-data` at one pinned
`OPENG2P_DATA_REF`; `scripts/themes/build_theme_sql.py farmer` renders the theme into
`registry-configurations/zz_oan_theme.sql`. The factory `OpenG2P-theme` row stays as it is today.

## NRLAIS land lookup on intake

The ODK and Pula enrichers fill a new farmer's lands from NRLAIS (`nrlais/land_data_enrichment.enrich_land`):

1. Ask NRLAIS directly (`fetch_from_nrlais`, through `nrlais/client.py`). A parcel, or "no such parcel", is used as it is.
2. Any other result (timeout, 401, 429, 5xx, time used up) sends that land and those after it to the
   land service, `POST /v1/lookups` (`queue_request_to_land_api_service`).
3. Lands still pending stay as entered; the land service updates them after approval
   (`nrlais/ingest.update_land_information`).

It never fails an intake. Set on the Celery worker:

| Variable | |
|---|---|
| `OAN_LAND_LOOKUP_ENABLED` | `true` turns the whole lookup on |
| `OAN_NRLAIS_BASE_URL` | `https://<host>/pub-api/v1`; without it step 1 is skipped |
| `OAN_NRLAIS_API_KEY` | secret; without it step 1 is skipped |
| `OAN_LAND_LOOKUP_URL`, `OAN_LAND_LOOKUP_API_KEY` | the land service; the key is a secret |
| `OAN_LAND_LOOKUP_BUDGET_MS` | time for each of the two steps: 8000 by default, 15000 at most |

### Validate in the Lands table

The Lands table has an Actions column with a Validate button (`nrlais/validate.py`,
`POST /oan/lands/validate` on the staff API, permission `changeRequest:create`). It looks the land
up as above, then saves the answer the way the land service's NRLAIS messages are saved
(`NrlaisIngestService.update_land_information`):

- a land on a form still draft or awaiting approval: on the form, whose approval covers it;
- a land of the register: a change request in the staff user's name from source
  `oan-land-validate`. AWE approves it at once and keeps it in its history, as it does the land
  service's NRLAIS messages (`awe_change_source.py`, `awe_meta_data/61_partner_auto_approve.sql`).

No answer changes nothing. The staff API needs the same `OAN_LAND_LOOKUP_*` and `OAN_NRLAIS_*`
settings as the Celery worker.

### Intakes entered in the staff UI

The staff API runs no enricher, so an intake entered and submitted in the staff UI reaches approval
without the NRLAIS and Fayda lookups. Two tasks scheduled by beat on the Celery worker pick these
intakes up (`worker.py`):

- `nrlais/recheck.py`, every minute: **every land on a form with a Land ID and no `nrlais_status`**,
  draft or awaiting approval (submitted first), whatever its source. Each is looked up as Validate
  does, and a found or not-found answer is saved on the form as NRLAIS's messages are
  (`NrlaisIngestService._save_on_form`); the form's own approval covers it. Lands of the register,
  and a land whose form was approved meanwhile, are left to the land service's sweep and Validate. No
  answer, a refused save or Master Data down is asked again after 5 minutes, then twice as long each
  time, up to 6 hours. Off unless `OAN_LAND_LOOKUP_ENABLED`.
- `nidp/recheck.py`, every 30 seconds: farmers whose Fayda ID changed (`ID_CHANGED`), and intakes,
  draft or awaiting approval, with a FAN, FIN or RID and no `fayda_response`. NIDP is asked as on
  arrival (`nidp/fayda_data_enrichment.py`); anything not verified is left to the dedup service. A **draft takes the
  status only**, as staff may be editing it: a verified draft is marked "details are added when it is
  submitted", and once submitted it is asked again and takes the details and photo. Off unless
  `OAN_NIDP_LOOKUP_ENABLED`.

### Who writes a farmer's Fayda status

The Fayda status (`nidp.fayda_data_enrichment.STATUS_FIELDS`: `fayda_validated`, `fayda_response`, `enrichment_status`,
`enrichment_remark` and each ID's status, description, expiry date and response) is written by the
registry's NIDP code alone: the arrival check, `nidp/recheck.py` and the dedup service's messages
(`nidp/ingest.py`). It is taken out of a partner's rows (Pula's updates included, and the arrival check
drops a sent status even when it is off), of a form saved by staff or a file import, and, at approval,
of any change request the registry did not make (`derivations.keep_registry_results`). So a changed FAN, FIN or RID always resets the status
(`67_fayda_id_changed.sql`) and is checked again; no save can mark an unchecked ID verified.

### Who writes a land's NRLAIS result

`nrlais_status`, `nrlais_checked_at`, `shape_type` and `shape_coordinates_json` say what NRLAIS answered
for the land's Land ID, and only the registry's NRLAIS code writes them (`nrlais/lookup.py`): the
enrichers' lookup, NRLAIS's messages, Validate and `nrlais/recheck.py`. They are taken out of:

- a partner's land rows, Pula's form and change request updates included, before the lookup;
- a land saved on a form by staff or a file import (the worker saving an enriched intake keeps them);
- at approval, any change request the registry did not make (`derivations.keep_registry_results`).

The registry's own change requests (NRLAIS's messages, Validate, the dedup service, Pula's updates)
are created with `change_request_source` `PARTNER` (`awe_change_source.REGISTRY_SOURCE`). The Staff
API never sets that field, and the platform's partner worker makes its `PARTNER` requests as `system`,
so `made_by_registry` cannot be claimed by a caller the way `created_by` or `source_partner_id` can.

A land given another Land ID loses its result, as it was another parcel's: on a form when it is saved,
in the register when the change request is approved. On a form `nrlais/recheck.py` looks it up again
within a minute or so, as it does every land added there; in the register the land service's sweep or
Validate does.
Other edits (size, unit, remark) keep NRLAIS's result and are not overwritten by it.
