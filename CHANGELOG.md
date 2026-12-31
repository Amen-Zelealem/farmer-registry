# Changelog

Notable changes to the Farmer Registry, newest first, in the format of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions are the repository version in `init.yaml` (see [release](docs/release.md)). Before this file, the history is
the git log and the pull requests.

## [Unreleased]

### Added

- Farmer file import: the template has a column for every answer the form needs before Submit, among them mother
  tongue, the Amharic names, consent and the kebele of the land. Older files are still read.

- Farmer record page: partner and Fayda changes use the original sections again. Typed language and income answers stay
  in those sections. Location names typed before "Other" units existed appear in Additional fields; each location
  name shows once.
- Intakes entered in the staff UI get the NRLAIS and Fayda lookups the Partner API's enrichers give: the Celery
  worker looks up in NRLAIS every land on a form (draft or awaiting approval) with a Land ID and no NRLAIS answer,
  from any source, and saves the answer on the form (`land_recheck.py`); lands of the register stay with the land
  service's sweep and Validate. And the Fayda recheck also takes submitted intakes whose Fayda ID was never checked
  (`fayda_recheck.py`).
- A Pula update to a registered farmer (named by `functional_record_id`) is made a change request by the Partner
  API at once (`pula_ingest.py`), as NRLAIS's and NIDP's are: one change request of all the section's rows,
  created by Pula Integration, with its AWE workflow started. A phone or land the farmer has is changed and any
  other is added. The platform's change request worker kept only the first row, as "system", with no workflow.

### Changed

- An NRLAIS lookup now saves the parcel's land use in NRLAIS's own wording (for example "Rain fed annual crops"),
  as Gen 1 holds it and the free-text Current land use field takes it. Before, only six exact names were translated
  to a code and anything else was dropped, so real parcels got no land use. NRLAIS's no-value words ("Undefined",
  "None") are left out, and the text is cut at 100 characters (`nrlais/client.py`).
- The Pula code has its own folder, `external_integrations/pula/`: `ingestion_pipeline/pula_ingest.py` is now
  `pula/ingest.py`, and the update rules it shares with the generic update enricher (`prepare_update`,
  `match_child_rows`) are in `pula/updates.py`. The enricher classes stay in `ingestion_pipeline/enricher_services`,
  where the platform loads them by name, and now only call the integrations: an intake's sections and their checks
  are in `pula/sections.py` (`prepare_sections`, `partner_rows`), the database checks on a new farmer in
  `pula/known_farmer.py`, and a registered farmer's update rows in `pula/updates.py` (`prepare_registered_update`).
  `pula/ingest.update_pula_information` takes Pula's updates, as NRLAIS's and NIDP's ingest do. The form and
  change request paths share one check of a phone or land row's key (`row_keys`), and every class and function
  has a one-line comment. Behaviour is unchanged, except that a phone without its number on a form update now
  reads "each phone needs its phone_number", as on a registered farmer's.
- The NIDP code has its own folder, `external_integrations/nidp/`: `nidp_lookup.py`, `fayda_recheck.py`,
  `ingestion_pipeline/nidp_message.py` and `nidp_ingest.py` are now `nidp/fayda_data_enrichment.py`, `recheck.py`,
  `message.py` and `ingest.py`, named as NRLAIS's are: `enrich_fayda` asks NIDP in steps (`fetch_from_nidp`,
  `read_answer`), and `ingest.update_fayda_information` (was `apply_result`) takes the dedup service's results.
  The SQL and constants the NIDP files each had their own copy of are kept once, and every class and
  function has a one-line comment. `common/helper.py` keeps only stateless functions (`_invalid` and
  `_message` are now `invalid_request` and `message_of`); the steps that read or write the registry
  (`refuse_pending`, `store_document(s)`, `check_coded_values`) are in the new `common/records.py`.
  Behaviour is unchanged.
- The NRLAIS code has its own folder, `external_integrations/nrlais/`, and the helpers the integrations share are
  in `common/helper.py`. `land_lookup.py`, `nrlais_client.py`, `land_validate.py`, `land_recheck.py`,
  `land_candidates.sql` and `ingestion_pipeline/nrlais_ingest.py` are now `nrlais/lookup.py`, `client.py`,
  `validate.py`, `recheck.py`, `candidates.sql` and `ingest.py`; `ingestion_pipeline/worker_token.py`,
  `documents.py`, `form_values.py` and `farmer_id.py` are merged into `common/helper.py`. The enrichment steps are
  in `nrlais/land_data_enrichment.py` (`enrich_land`, `fetch_from_nrlais`, `queue_request_to_land_api_service`),
  `save_change` is `update_land_information`, and the worker's AWE token is in `common/service_token.py`, so
  `common/helper.py` holds only stateless functions. Behaviour is unchanged.
- The rules for unfinished and refused dates also hold in the date box of widget package 1.2.0, which has a field each for day, month and year.
- The read-only Ethiopian-calendar livestock date reads “Count date EC”, matching its Gregorian “Count date” field.
- A date left unfinished brings back the date from before it was entered, never a mixture of both, and "Enter the full date" stays until the date is finished, cleared or saved.
- File imports no longer send the retired Farmer photo intake section.
- Personal information displays “Has a personal phone” as a read-only value derived from the phone rows; staff answer it once on each phone row.
- ODK and file import store the farmer's location hierarchy as an object, and search responses safely omit legacy text values.
- Phone rows no longer default “Has personal phone” to Yes. Staff must choose Yes or No for each web-entered number, with visible guidance that the farmer's own number or another person's number is needed; ODK, imports, and earlier rows remain accepted without this web-only answer. Relationship choices no longer offer Head or SELF, while stored head rows continue to display “Head of household”.
- The staff portal shows the ARTI logo and tab icon: openg2p-data is pinned to `7c216d4` (its PR #119; was `d5dc819`). The import workbook is rebuilt at the new pin; its code
  lists are the same.
- Farmer list API results include record status after the existing columns (`ACTIVE`, `INACTIVE`, or `ARCHIVED`);
  the first six columns and which farmers are found are unchanged.
- The eight Yes/No questions on record pages and intake forms use dropdowns, with their boolean values and required answers preserved.
- The household relationship question reads “Relationship to the head (needed with a household)”.
- Plain true and false values read Yes and No, including on administration screens.
- Seed checks validate sections on record and intake tabs while allowing unattached legacy rows to remain after an upgrade.
- Woreda (Other) and Kebele (Other) show, under the location, as soon as "Other" is picked at that level of the
  location, and are required on Farmer registration (optional on data migration). A text widget variant,
  `oan-location-other`, reads the level from the path the location widget saves at every step (the platform holds
  back a required location until it is complete). Moving the location from that "Other" to a listed unit empties
  the typed name. The location stays required while Woreda (Other) is empty, as before. Needs the "Other" units
  in each environment's Master Data (openg2p-data #118: `<zone>_OTHER_WOREDA`, `<woreda>_OTHER_KEBELE`).
- db-seed pins openg2p-data `d5dc819` (its PR #118, the "Other" woreda and kebele units by level; was `ab99646`).
  The import workbook is rebuilt at the new pin; its code lists are the same.
- ODK sync: a woreda or kebele answered "other" is the "Other" unit under the unit picked above it (the kebele of an
  "Other" woreda is its "Other" kebele), not the end of the location; the typed name is kept beside it.
- A farmer's Fayda status is written by the registry's NIDP code alone (`nidp_lookup.py`): it is taken out of a
  partner's rows (Pula's updates included), of a form saved by staff or a file import, and, at approval, of any
  change request the registry's own code did not make (`derivations.keep_registry_results`), so a changed Fayda ID
  always resets it and no save can mark an unchecked ID verified. The Fayda recheck also takes drafts, writing the
  status only; a verified draft takes its details once it is submitted (`fayda_recheck.py`).
- A Pula land update to a farmer on a draft or pending form adds a land the form does not have (another land id)
  instead of refusing it: the new land is linked to the farmer and looked up in NRLAIS, as a new farmer's lands
  are (`pula_ingest.add_lands`). A land without a land id, and a phone the form does not have, are still refused.
- A Pula land update to a registered farmer refuses a land without a land id, as it already refused a phone without
  a number: it was added as a new land by every update that carried it (`match_child_rows`).
- A land's NRLAIS result (`nrlais_status`, `nrlais_checked_at`, `shape_type`, `shape_coordinates_json`) is written
  by the registry's NRLAIS code alone (`land_lookup.py`): it is taken out of a partner's land rows (Pula updates and
  the enrichers), of a land saved on a form by staff or a file import, and, at approval, of any change request the
  registry's own code did not make. The registry's change requests (NRLAIS, Validate, the dedup service, Pula
  updates) are created with `change_request_source` `PARTNER`, which the Staff API cannot set. A land of the
  register given another Land ID loses its result at approval, as a form's land already did.
- The staff portal shows the OAN logo, and an OAN icon on the browser tab, in place of the OpenG2P ones: db-seed
  pins openg2p-data `ab99646` (its PR #115; was `22bdfd8`). The import workbook is rebuilt at the new pin; its code
  lists are the same.
- "Other" answers on both Farmer intake forms, as ODK form 2.4.4 asks them (tasks 7.10 – 7.15); every box reads
  "… (Other)":
  - Primary and local language: the dropdowns and their boxes move to Personal Information, under the
    farmer's-language names, so the box shows right below the "Other" it answers.
  - Woreda and kebele: the boxes are always shown, with the hint "Only if not in the list"; the location is
    required until a woreda is typed.
  - Household income: "Sources of income" reads "Household income", with its box right under it.
  - Land kebele: a new box (`Land.other_land_kebele`); the kebele is required until one is typed.
  - Primary cooperative and cooperative union: picked from Master Data (they were typed), with a box for
    "Other PC" / "Other CU" (`MembershipDetails.other_primary_cooperative`, `other_coop_union`).
  - ODK sync fills these columns; the typed name no longer replaces the kebele or name.
- Personal Information shows the names as Gen1 does: a bold capital heading over each column (English, Amharic,
  Farmer's language; new `oan-heading` widget) and the labels First name, Father's name, Grandfather's name.
- The Farmer record no longer shows the Fayda ID verification card (the platform's id-authentication: no
  authentication service is set up for it; its definition stays, 22_retired_rows.sql takes it off existing
  databases). PSUT is shown in Identity, where staff can edit it. Pula ID and the two ODK ACK IDs are shown in
  Import Information, read-only and only when they have a value.
- "Is there any other farmer in the household who has separate land?" is always shown and asked of every farmer
  (Yes or No, required on Farmer registration, optional on the data migration form); it was shown only once the
  farmer answered Yes to being the household head.
- Household information: "Other land owner" (a required Yes/No radio) has no default. The default No was drawn as
  ticked but not kept as the answer, so Next reported it required until Yes and then No were clicked; the officer
  now picks Yes or No, as for the other required radios.
- The Farmer record shows what the intake forms ask: the Farmer tab lists its sections in the intake order
  (consent, National ID, Fayda ID verification, identity, location, personal, phones, socio economic, GPS, import
  information), and the Documents, Email and Data migration related fields sections are off the record (their
  definitions and stored values stay, and the data migration form keeps its section; 22_retired_rows.sql takes them
  off existing databases). The record's Crops and Livestock
  tables use the intake's columns: Ethiopian-calendar dates added; End use, Breed, Sex, Body condition and
  Production type no longer shown.
- The Farmer registration (data migration) form asks nothing as required except the farmer's data consent: no
  field, table or table column is required, and no rule makes one required, on save, Next, validate and Submit.
  The server's own required rules are skipped while saving or validating that form (migration_form.py's
  on_migration_form): required table columns (phone number, land ownership, crop commodity, livestock type and
  count, member names), the household size and member counts, a phone row's number, a member's relationship to
  the head, and a Fayda ID when "Has a Fayda ID" is Yes. Values that are entered are still checked: household
  counts must be non-negative whole numbers, size at least 1, children and elderly not above a given size, and
  male plus female not above size once all three are given; number-less phone rows stay stored (with their
  primary flag counted in validation) but are left out of the farmer's phone list. Farmer registration keeps
  every rule.
- UI findings on the Farmer forms (both intake forms and the record): Personal Information has three columns, not
  four (English names, then gender and birth date; Amharic names, then the Ethiopian date and age; the names in the
  farmer's language, then the phone question), so the labels are no longer cut off; the
  questions read short (Marital status, Education level, Sources of income, Commodities (past 2 years), Livestock
  owned, Knows exact birth date, Has a personal phone) and "Middle name" reads "Father's name"; numbers start at the
  left as text does; the phone dialog puts the country code beside the number and shows the international number
  and the date collected only once they have a value; National ID Information no longer prints "Farmer photo" beside the photo.
- Staff pick dates in the Gregorian calendar, in place of the Ethiopian one. The Ethiopian calendar fields on the
  forms fill as the date is picked, not only after saving. Stored values do not change.
- The farmer photo is in National ID Information, below the FAN and RID, on both Farmer intake forms. The
  registration form no longer has a Farmer photo section and the Data migration related fields no longer show it, so
  the two forms have the same sections apart from farm inputs and the Data migration related fields.
- Farm inputs (Agricultural Input, Access to Resource and Access to Finance) is off Farmer registration and at the end
  of the data migration form, before the Data migration related fields. The ODK, Pula, file import and imported
  records templates leave it out, so their fertilizer, pesticide, machinery, finance and water source answers are
  no longer saved; the sample loader no longer loads farm inputs.
- The Documents section is off both Farmer intake forms; a farmer's documents are added on the record, whose
  Documents section is unchanged. The ODK, Pula, file import and imported records templates no longer send it (an
  ODK identity document is not saved; land certificates stay on the land and the photo in National ID Information),
  and the sample loader no longer uploads an identity document.
- The Data migration related fields show the FIN's expiry date, status, validated, description and response, read-only,
  as National ID Information shows the FAN's and the RID's. FIN validated and FIN response are new Farmer columns, set
  when NIDP checks the FIN (nidp_lookup.py, nidp_message.py). The FIN itself is still not shown.
- Yes/No questions: a radio that is not required offered a "-" (no answer) choice. The optional ones, Is a farmer,
  Father included and Mother included, are Yes/No dropdowns, as a crop's Is diseased is: "Select" leaves them empty
  (null). Another land owner (required on Farmer registration, no longer by the household's server rule) and "Is
  there any other farmer in the household who has separate land?" (required of a household head) are required
  radios: Yes or No. On a new form or row: No for Another land owner, Father included, Mother included and a crop's
  or livestock row's Is diseased; Yes for Is a farmer and a new phone's Is own phone.
- The Farmer registration (data migration) form asks its Yes/No questions as optional dropdowns, except the
  farmer's data consent, a required radio on both forms: "Select" leaves an answer empty (null), so a record from an
  earlier system that lacks one can be saved and submitted. The sections are unchanged and shared with Farmer
  registration, which keeps its radios and required questions; the data migration form is served and checked
  relaxed (register_domain/services/migration_form.py, used by render_intake_form and the save and submit checks).
- Intake sections lay their fields out in balanced columns: Identity (two and two, its left column was empty), Socio
  Economic Data (education level moves left), Import Information and Enumerator details (two columns, as Identity).
- Household information: Household size, Male members and Female members are required on both Farmer forms, as
  the household's server rule already required them; the labels are shorter (Male members, Female members, Other
  land owner) so they fit the section's three columns.
- National ID Information shows the RID as it shows the Fayda ID: expiry date (it was in the Data migration related
  fields), status, validated, description and response. RID validated and RID response are new Farmer columns, set
  when NIDP checks the RID (nidp_lookup.py, nidp_message.py). The FIN status and description are no longer shown: the
  FIN is not shown on any screen. Their values are kept and NIDP still sets them.
- The farmer's Data migration related fields also show, read-only, the legacy state, registration date and occupation,
  each land's certificate flag, each crop's and livestock row's Ethiopian-calendar date and each household member's
  registration date, so staff can check migrated data.
- The dev connector definition for ODK project 7 polls the form `farmer_profile_test` (the Gen1 form published there),
  so a Farmer upgrade no longer resets its form id.
- The Farmer intake forms ask, as the ODK form does and in metadata only: Location Information asks the primary
  language (mother tongue, required) and the Local Language, each with Other typed, in place of one Farmer's
  language; the household questions say "Are you the household head?" and show the household search only for a
  farmer who is not the head; Personal Information asks "Do you have a personal phone number?" (required); a land's
  unit is Hectare and read-only (lands from earlier systems keep theirs); and Access to finance is optional in a
  Farm Inputs row, which the ODK form does not ask.
- NRLAIS land changes and NIDP Fayda profile changes to a registered farmer, and the Lands table's Validate, are
  approved by AWE itself: every stage skips for these by their `change_source` and section (`awe_change_source.py`,
  `awe_meta_data/61_partner_auto_approve.sql`), so each is approved at once and kept in AWE's history. The
  `nrlais-approver` and `nidp-approver` accounts' rules are gone, as are `REGISTRY_EXTENSIONS_PARTNER_UPDATE_MODE`
  and its per-source settings.
- The dedup service's Fayda result for a farmer still on a draft or pending form is saved on the form (`nidp_ingest.save_on_form`), as NRLAIS and Pula updates are; the answer is `intake-form:<submission id>`.

### Removed

- Staff-role approver rules: approvals name `alex.carter` then `nina.patel`, plus `admin`, as OpenG2P's reference setup names users.

### Internal

- Prod (ATI) is pinned to `1.0.2-staging.8`, the staging rc staging ran (promoted from `1.0.2-develop.52`, source
  `03170b9c`), instead of `1.0.2-develop.41`, which staging never ran. The prod pin names its `sourceCommit` and
  `promotedFrom`, `oan_chart.py verify` checks them against the archive, and a test refuses a develop build for prod.
- The `chart` check renders the prod pin with the ATI values (`ci/validation/check_prod_pin.sh`). It found that the
  land certificate preview (#415) framed `minio-farmer.<domain>`, which ATI does not serve and oan-helm's hosts check
  refuses: the prod layer now sets `CSP_SRC_FRAME` to Garage (`garage-oan.<domain>`), as ATI sets `CSP_SRC_IMG`.
- `meta_data/site-configuration/` is gone; the seed uses OpenG2P's folders only. Changes to stored data are in `data_migrations/` and run when the staff API starts; the seed checks are in `ci/validation/seed_checks/`.

- CI runs the staff UI's override tests, and lint covers all Python for unused and duplicate definitions (`ruff.toml`).
- Form, tab, register and screen-text definitions are written once, as rows, in `meta_data/register-metadata/` and `registry_languages.sql`. The 34 patch files that rewrote them after seeding are gone. A seeded database is unchanged.
### Added

- Farmer record: the Fayda ID verification card is back on the Farmer tab, after the identity.
- Staff portal roles approve through the workflow engine: Data Validator (change requests) or Intake Validator
  (intake) at stage 1 and Data Supervisor at stage 2, as AWE role rules on the staff portal client
  (`awe_meta_data/70_staff_role_approvers.sql`). Before, only the named officers and `admin` were ever assigned an
  approval task, so a Data Supervisor saw no Approve or Reject buttons.
- ODK and Pula intakes look their lands up in NRLAIS directly; a land NRLAIS gives no answer for goes to the land service (`POST /v1/lookups`). Off until `OAN_NRLAIS_BASE_URL` and `OAN_NRLAIS_API_KEY` are set on the Celery worker.
- Lands table: a Validate button re-checks a land in NRLAIS. A land on a form gets the values at once; a land of the register gets a change request that AWE approves at once.
- Guard tests for contracts between files that nothing checks at runtime (#342, #343, #344):
  - base model columns match the platform pin;
  - every seed INSERT has ON CONFLICT;
  - consent scope ids are releasable by the DCI search response;
  - `search_text` is built from real columns;
  - AWE policy keys join across the registry and AWE seeds.
- Coverage report of `farmer-extension/src` in `ci/validation/validate.sh`, with no minimum yet (#345).
- `ci/README.md`: where each check runs (#345).
- `docs/deployment.md`, `docs/release.md` and this changelog.
- Lands table: the certificate column shows Attached with a Preview of the stored image or PDF, as the parcel shape has View map. The file is streamed through the staff UI (`/api/oan/document-preview`), so it opens under the page's own origin.

### Fixed

- The Celery worker opens a new database connection at every use. Its tasks run on separate event loops and shared
  pooled connections, so an attempt could fail with "attached to a different loop".
- The ARTI logo in the staff portal header shows 32 px tall and no longer overflows the header: openg2p-data is
  pinned to `228300d` (its PR #120; was `7c216d4`).
- An "Other" answer reads "Other", not "Other relative" (Gender, and any list or location whose value is
  "Other"). The translation of the code "Other" was the relationship's "Other relative"; the relationship to the
  head now shows Master Data's own name, "Other", as Gen1 and ODK do.
- The Amharic names (First, Father's and Grandfather's name in Amharic) reach Crop Sown: the DCI search answer and
  the profile notice send them, and the `farmer_reference` consent scope releases them.
- Gen1 ODK: each additional farmer on a submission now also becomes a farmer record of their own, with their ID, phones, land, crops, livestock, inputs and cooperative answers. They stay listed as a member of the head's household; their record is not linked to it.
- Gen1 ODK: family size and male, female and children counts are kept as answered when they cover the members listed. A registered farmer the head names by ODK Farmer ID is listed as a member.
- A refused answer in an ingested form is left blank; the other answers of its section are saved. Before, the whole section was dropped.
- A saved draft no longer opens with every filled section marked "Modified", which blocked Submit until each was saved again.
- Farmer intake form: no row is lost or mixed up when a section with a table (household members, phones, lands, crops,
  livestock, farm inputs) is saved more than once. The portal gave rows an id by their place in the server's last
  answer; a row now keeps its own id (`oan/intake/ownRows.ts`). The farmer's own row among the members keeps its id and
  its other fields when the Household Head answer changes to No and back. When "diseased" or a "used" answer changes
  from Yes to No, the disease or the amount is emptied too; values the form does not show stay. A new row still
  sends every required field, so the server refuses an incomplete one as before.
- The head's row in Household members is no longer marked for deletion on a saved or submitted farmer form. The household entered in the same form was read as an existing household picked in the lookup.
- Next on Household members no longer checks the household in the browser. A form with no member listed can go on, and the head is not compared with the farmer. The server's own checks on the rows are unchanged.

### Changed

- Required fields follow Gen1 (OAN_Registries). A farmer needs only First Name and Father's Name (the middle name); a land row needs ownership type and area, a crop row the crop, a livestock row the type and number, a phone row the number and type. Every other required flag and "require" rule is cleared (`89_zz_gen1_required_parity.sql`, with `90_checks.sql` checking it).
- A farmer no longer needs a household. The head, relationship and male/female count rules no longer block a farmer's form; picking an existing household and entering a new one together is still refused.
- Farmer intake: every cooperative and cluster membership field, the identity document type and its file are optional. A file import or ODK row that lacked only these now goes to approval instead of staying a draft.
- Not every household member has to be registered: the members (at least the head) may be fewer than the household size, and approval keeps the declared counts. More members than the size is still refused.
- The server no longer refuses a Land's `current_land_use` that is not on the CURRENT_LAND_USE list. Gen 1 production holds the land system's own wording (Rain fed annual crops, Built up area, ...), which the migration carries over as it is.
- Pula intakes: a new farmer whose `pula_id` the registry already has (a registered farmer, an intake in hand, or a message on its way to one) is refused, and the identity row must carry a `pula_id`. The message contract is [docs/pula-intake.md](docs/pula-intake.md).
- Pula seed rows (`65_pula_ingestion.sql`) are fully upserted, as ODK's are: every seed run puts them back to the file.
- The Partner API's signature and once-only checks, the ingested intake's creator and the worker's token, shared by ODK, Pula, NRLAIS and NIDP, move from `odk/` to `ingestion_pipeline/` (`signed_ingest.py`, `signature.py`, `actor.py`, `worker_token.py`); inline files are stored by `ingestion_pipeline/documents.py`. Error texts name a partner message, not an ODK one.
- Consolidate the Farmer Registry domain into `openg2p_registry_farmer_extension` (G2R-635).
  The staff API, partner API and Celery install that one package on the OpenG2P platform.
  The seed image takes metadata and templates from the package; the sample loader and reporting SQL stay under `docker/db-seed/`.

### Known issues

- The sanity consent scopes in `helm/openg2p-farmer-registry/values.yaml` (`registry.sanity.dataScopes` and
  `deniedScopes`) are not releasable at the pinned platform. They are listed in `test/unit/test_consent_scopes.py`.

