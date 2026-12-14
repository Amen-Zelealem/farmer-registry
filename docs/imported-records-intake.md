# ATI Imported Records farmer intake: message contract

This is what the Farmer Registry accepts from ATI Imported Records (`oan-import-external-records`,
module `g2p_ati_gen2_publish`, payload format **Farmer Registry intake (signed)**) for a **new farmer**,
and what it does with it. It is the [Pula intake contract](pula-intake.md) with another sender,
data model and source, and no farmer id of its own: everything that page says about the envelope, signing, message ids,
sections, lands, households, files, answers and processing holds here.

| | |
|---|---|
| Endpoint | `POST {partner-api}/partner/ingest_data?data_model=IMPORTED_RECORDS_TO_FARMER_INTAKE` |
| Sender | `ati-imported-records-partner`, an active partner in Partner Management with an RS256 key |
| One message | One farmer, sent when the farmer draft is published in Imported Records (or submitted, as configured) |
| Result | A new **Farmer registration** intake (`farmer_ingestion_intake`), created by "ATI Imported Records" |
| Seed | the `imported_records_to_farmer_intake*` rows in `farmer-extension/.../meta_data/`: `data-models/data_models.sql`, `registry-inbound-message-rules/incoming_model_key_paths.sql`, `incoming_model_semantic_patterns.sql`, `incoming_templates.sql`, `register-metadata/g2p_registry_documents.sql` |
| Registry code | `CONNECTORS["IMPORTED RECORDS"]` in `ingestion_pipeline/enricher_services/g2p_farmer_enricher_services.py` |

## Differences from Pula

| | Pula | ATI Imported Records |
|---|---|---|
| Data model | `PULA_TO_FARMER_INTAKE` | `IMPORTED_RECORDS_TO_FARMER_INTAKE` |
| `header.sender_id` / JWT `iss` | `pula-partner` | `ati-imported-records-partner` |
| `farmer_identity[0].import_source` | `PULA` | `Imported Records` |
| The source's farmer id | `pula_id` (required) | None: nothing is added to the intake besides `import_source` |
| Intake creator | Pula Integration | ATI Imported Records |
| Approval | `service-account-pula-approver` (`awe_meta_data/60_pula_approver.sql`) | The default Farmer intake policy: registry staff approve it |

Pula's farmer is refused when the registry already has its `pula_id`. Imported Records sends no id, so its
intakes go through the registry's usual duplicate checks (intake against register and intake against intake),
like a farmer registered by staff. Sending the same message again is still accepted once only (its `message_id`).

## Where the record comes from

`farmer_identity[0]` carries the record's source, kept on the farmer:

| Field | Value |
|---|---|
| `import_source` | `Imported Records` (stored, not shown on the form) |
| `import_sources` | The source databases the imported record came from (Imported Records "Source DBs") |
| `enrichment_status`, `enrichment_remark` | The draft's enrichment status and remark |
| `enumerator_name`, `enumerator_user_id`, `data_collection_date` | The Imported Records user who made the draft, and when |

## Field mapping

The farmer draft's answers, by the "Farmer registration" form's question, and where they are saved.
Codes are the registry's Master Data codes (ETH-OAN pack); Imported Records' selection values and master data
already use them.

| # | Question | Draft field | Intake section.field |
|---|---|---|---|
| 1 | Household head | `hh_is_household_head` | `farmer_household_lookup.is_household_head` |
| 2 | PSNP user | `is_psnp_user` | `farmer_socio_economic_health.is_psnp_user` |
| 3 | Has a National ID (Fayda) | `has_national_id` | `farmer_identity.has_national_id` |
| 4–7 | Region, zone, woreda, kebele | `region_id` … `kebele_id` (Master Data codes) | `farmer_location.geo_code_hierarchy_json`, `geo_lowest_level_value_id` |
| 8 | Primary language (mother tongue) | `primary_language_id` | `farmer_personal_details.mother_tongue`, `language_spoken` |
| 9–11 | Names (English) | `given_name`, `family_name`, `gf_name_eng` | `farmer_personal_details.first_name`, `middle_name`, `last_name` |
| 12–14 | Names (Amharic) | `first_name_amh`, `family_name_amh`, `gf_name_amh` | `…first_name_amharic`, `father_name_amharic`, `grandfather_name_amharic` |
| 15–17 | Names (local language) | `first_name_other`, `family_name_other`, `gf_name_other` | `…first_name_local`, `middle_name_local`, `last_name_local` |
| 18 | Gender | `gender` | `farmer_personal_details.gender` (`Male`, `Female`) |
| 19 | Date of birth (E.C.) | `birthdate_ec`, `birthdate` | `farmer_personal_details.birth_date_ec`, `birth_date` |
| 20 | Age | `age` | `farmer_personal_details.estimated_age` |
| 21 | Has a personal phone | `has_personal_phone`, phone lines | `farmer_personal_details.has_personal_phone`; `farmer_phones` (`phone_number`, `phone_type`, `is_own_phone`, …) |
| 22 | Farming type | `farming_type` | `farmer_socio_economic_health.farming_type` |
| 23 | Marital status | `martial_status` | `farmer_personal_details.marital_status` |
| 24–27 | Family counts and size | `number_of_males_in_family`, `number_of_females_in_family`, `number_of_children_in_family`, `size_of_family` | `farmer_socio_economic_health.family_male_members`, `family_female_members`, `family_children`, `family_size`; a head's `household_information` |
| 28 | Education level | `education` | `farmer_personal_details.education_level` |
| 29 | GPS location | `latitude`, `longitude` | `farmer_location.latitude`, `longitude` |
| 30 | Land ownership type | land `ownership_type` (a family gift is sent as `owner`, remark "Family gift") | `farmer_lands.land_ownership_type` |
| 31 | Land kebele | land `land_kebele_id` | `farmer_lands.land_kebele` |
| 32 | Other land kebele | land `other_land_kebele` | `farmer_lands.land_kebele` (the typed name, when no kebele is chosen) |
| 33 | Land ID | land `land_id` | `farmer_lands.land_id` |
| 34 | Total land area (ha) | land `total_land_area` | `farmer_lands.land_size`, `unit` = `HECTARE` |
| 35 | Land certificate (photo) | land `land_certificate` | `farmer_lands.certificate_storage_id` (an inline file, stored as a registry document) |

The Fayda ID lines go to `farmer_identity`: a 16-digit UID is `foundational_id` (FAN), a 12-digit one
`fin`, an RID `rid`, a Farmer ODK ACK ID `odk_farmer_id`. A household head also gets `hh_members` (the
head) and `household_information`. Crops, livestock, farm inputs and membership are not sent in this
format.

## Running it

* **Partner Management:** `ati-imported-records-partner` is active, with the public key and `kid` Imported Records signs with.
* **Imported Records:** Imported Records → Configurations → Settings: *Send farmers to the Registry* on, Partner API URL,
  payload format *Farmer Registry intake (signed)*, Partner ID, Key ID and the RSA private key (PEM).
  Deliveries, with the registry's correlation id or error, are under Configurations → Registry Deliveries;
  failed ones are retried every 10 minutes, each with a new signature and the same message id.
* **Worker:** as for Pula, `REGISTRY_CELERY_WORKERS_AWE_*` must be set, or intakes are finalized without
  starting approval.
* **Tests:** `farmer-extension/tests/test_imported_records_intake.py`.
