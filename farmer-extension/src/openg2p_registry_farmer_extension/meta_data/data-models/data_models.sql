-- When a request does not name its data model, the platform tries every row's
-- pattern, so each pattern must be "<jsonpath>=><regex>": a bare "*" makes the
-- matcher raise "Invalid pattern format" and the ingest fails with SYS-ERR-001.
-- The pattern is part of the upsert so a database seeded with "*" is repaired
-- by a plain upgrade.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('c331ba96-ac35-4014-9d13-4ef327f6b79b','DCI','$.body.header.data_model=>^DCI$','1f0953d4-f0fb-4336-a126-4d0519a74ffc','TRUE')
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

-- DCI response template: dci_commons_response.json.j2

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('873c2342-cfde-5db4-9f9f-6e491a5001f7','FARMER_REFERENCE_CHANGED_V1','$.body.message.payload.event_type=>^farmer_reference[.]changed[.]v1$',NULL,TRUE),
-- dfa42fcf-d9f2-5d75-9c11-41ace99c105e = uuid5(NAMESPACE_URL, 'urn:oan:data-model:FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1')
('dfa42fcf-d9f2-5d75-9c11-41ace99c105e','FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1','$.body.message.payload.event_type=>^farmer-registry[.]farmer-profile[.]changed[.]v1$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
-- 19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb = uuid5(NAMESPACE_URL, 'urn:oan:data-model:FARMER_REGISTRY_FARMER_PROFILE_V1')
('19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb','FARMER_REGISTRY_FARMER_PROFILE_V1','$.body.message.payload.event_type=>^farmer-registry[.]farmer-profile[.]v1$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "is_active" = EXCLUDED."is_active";

-- ODK submissions from the connector service become Farmer intakes.
--
-- The connector (openg2p-connector-service) polls ODK Central and posts each
-- submission to the Partner API as
--
--   POST /partner/ingest_data?data_model=ODK_TO_FARMER_INTAKE
--   {"header":  {"message_id": ..., "sender_id": <partner id>, "signature": ...},
--    "message": {"payload": {<the ODK submission, repeat groups expanded>}}}
--
-- The Partner API wraps the request as {"body": <request>}, so every path
-- starts at $.body. OAN checks the signature and accepts each message id once
-- (ingestion_pipeline/signed_ingest.py). The worker classifies the payload onto the Farmer Ingestion
-- Intake form, the OAN enricher (OdkToFarmerIntakeEnricher, odk/enricher.py)
-- stores the submission's photos and files as registry documents and maps it
-- onto the form's sections, odk_to_farmer_intake.j2 hands those sections to the
-- worker, and the intake goes for approval.
--
-- The connector names the data model by its mnemonic, ODK_TO_FARMER_INTAKE,
-- which its configuration carries; the platform resolves the row by that
-- mnemonic. The mnemonic and the row ids both name the flow: ODK to Farmer
-- intake. Every row is upserted on its fixed id, so a re-run changes nothing.

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
-- The DCI commons response template answers the connector.
('odk_to_farmer_intake','ODK_TO_FARMER_INTAKE','$.body.header.sender_id=>^.*$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

-- File import to the Farmer intake: the data model behind the native "Import
-- from file" menu (configuration: registry-configurations/g2p_registry_import_file_configurations.sql).
--
--   The import worker wraps every file row as
--   {"headers": {"message_id", "sender_id", "signature"}, "body": <flat row>}
--   and names the data model, the register and the intake form itself, so the
--   stage that classifies by pattern is skipped and the patterns below never
--   have to match.
--
-- The model has its own key paths, its own pattern with the identity
-- pass-through enricher (the Jinja template does all the mapping) and its own
-- template, farmer_file_import_intake.j2 (the farmer_ prefix because
-- the registries share one templates bucket). The ODK model
-- (odk_to_farmer_intake) is not used by file import and is not touched here.
--
-- This folder sorts after data-models/ and registry-inbound-message-rules/.
-- Idempotent: every row has a fixed id and is upserted.

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('file_import_to_farmer_intake','FILE_IMPORT_TO_FARMER_INTAKE','$.headers.sender_id=>^Staff Portal$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET
    "data_model_mnemonic" = EXCLUDED."data_model_mnemonic",
    "pattern_for_data_model" = EXCLUDED."pattern_for_data_model",
    "is_active" = EXCLUDED."is_active";

-- Partner API data model for NRLAIS land change requests (external_integrations/nrlais/ingest.py).
-- The message is DCI-shaped: "signature", "header" and "message", with the one
-- record in message.search_response[0].data.reg_records[0]. It keeps its own data
-- model because the DCI one does not verify signatures. The rows are upserted, so
-- a registry seeded with the earlier message.payload shape moves to this one.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('nrlais_land_update','NRLAIS_LAND_UPDATE','$.body.header.sender_id=>^nrlais-land-partner$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO NOTHING;

-- Pula (Mavuno) farmer intakes: one DCI record per signed message, read by
-- G2PDciFarmerCreateEnricherService. Contract: docs/pula-intake.md.
-- Rows are upserted, so every seed run resets them to this file.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('pula_to_farmer_intake','PULA_TO_FARMER_INTAKE','$.body.header.sender_id=>^pula-partner$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

-- Partner API data model for the national ID dedup service's Fayda results on approved
-- farmers (external_integrations/nidp/ingest.py). The message is {"header", "message"} with the
-- signature in header.signature and the result in message.payload, the RS256 scheme of ODK and
-- Pula. The sender id must be the dedup service's partner id (FARMER_DEDUP_GEN2_PARTNER_ID).
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('nidp_fayda_update','NIDP_FAYDA_UPDATE','$.body.header.sender_id=>^nidp-dedup-partner$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO NOTHING;

-- ATI Imported Records (oan-import-external-records, g2p_ati_gen2_publish) farmer intakes:
-- one farmer per signed DCI message, read by G2PDciFarmerCreateEnricherService
-- like Pula's, with import_source "Imported Records". Contract: docs/imported-records-intake.md.
-- Rows are upserted, so every seed run resets them to this file.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('imported_records_to_farmer_intake','IMPORTED_RECORDS_TO_FARMER_INTAKE','$.body.header.sender_id=>^ati-imported-records-partner$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";
