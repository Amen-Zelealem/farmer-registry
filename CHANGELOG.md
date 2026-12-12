# Changelog

Notable changes to the Farmer Registry, newest first, in the format of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions are the repository version in `init.yaml` (see [release](docs/release.md)). Before this file, the history is
the git log and the pull requests.

## [Unreleased]

### Fixed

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

### Added

- ODK and Pula intakes look their lands up in NRLAIS directly; a land NRLAIS gives no answer for goes to the land service (`POST /v1/lookups`). Off until `OAN_NRLAIS_BASE_URL` and `OAN_NRLAIS_API_KEY` are set on the Celery worker.
- Lands table: a Validate button re-checks a land in NRLAIS. A land on a form gets the values at once; a land of the register gets a change request that the land service's NRLAIS approver approves once NRLAIS confirms the values.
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

### Known issues

- The sanity consent scopes in `helm/openg2p-farmer-registry/values.yaml` (`registry.sanity.dataScopes` and
  `deniedScopes`) are not releasable at the pinned platform. They are listed in `test/unit/test_consent_scopes.py`.
