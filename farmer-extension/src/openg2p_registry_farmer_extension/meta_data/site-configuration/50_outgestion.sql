-- What the Farmer registry gives Crop and Livestock (templates under
-- oan-extension/templates/, uploaded by the seed with LOAD_TEMPLATES=true).
--
-- 1. The DCI search response: the farmer extension's template with the
--    farmer_reference block added as its last object (farmer_dci_search_response.j2).
--    Partners read it through the signed,
--    consent-checked DCI search; the Consent Manager scope "farmer_reference"
--    releases that block only.
-- 2. The change notice: on every approved farmer change, outgestion publishes
--    farmer-registry.farmer-profile.changed.v1 (farmer id and Fayda ID, no
--    personal details) to the WebSub topic of the same name. The hub stores it
--    in Kafka as farmer_registry_farmer_profile_changed_v1.
--
-- The data model (mnemonic FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1), the
-- event type and the topic name are what Crop and Livestock subscribe to
-- (integrations/farmer-reference/config.yaml). The document, template and topic
-- rows are this registry's own and are named after the flow they serve.
--
-- The notice was published earlier as farmer_reference.changed.v1 on the topic
-- oan.farmer-reference.changed.v1 (data model FARMER_REFERENCE_CHANGED_V1,
-- rows farmer_reference_changed_v1_*). Those rows still publish on the old topic
-- until the receivers move to the new one (see below).

INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('farmer_dci_search_response_document','farmer_dci_search_response.j2','templates','farmer_dci_search_response.j2','seeder','2026-10-25 00:00:00'),
('farmer_reference_changed_v1_document','farmer_reference_changed_v1.j2','templates','farmer_reference_changed_v1.j2','seeder','2026-10-25 00:00:00'),
('farmer_registry_farmer_profile_changed_v1_document','farmer_registry_farmer_profile_changed_v1.j2','templates','farmer_registry_farmer_profile_changed_v1.j2','seeder','2026-11-06 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

-- The farmer extension seeds OUT-TMPL-1 with its own document; the OAN layer
-- runs after it and points the Farmer DCI response at OAN's.
UPDATE "public"."outgoing_templates" SET "template_document_id" = 'farmer_dci_search_response_document'
WHERE "template_id" = 'OUT-TMPL-1' AND "template_document_id" IS DISTINCT FROM 'farmer_dci_search_response_document';

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('873c2342-cfde-5db4-9f9f-6e491a5001f7','FARMER_REFERENCE_CHANGED_V1','$.body.message.payload.event_type=>^farmer_reference[.]changed[.]v1$',NULL,TRUE),
-- dfa42fcf-d9f2-5d75-9c11-41ace99c105e = uuid5(NAMESPACE_URL, 'urn:oan:data-model:FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1')
('dfa42fcf-d9f2-5d75-9c11-41ace99c105e','FARMER_REGISTRY_FARMER_PROFILE_CHANGED_V1','$.body.message.payload.event_type=>^farmer-registry[.]farmer-profile[.]changed[.]v1$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('farmer_reference_changed_v1_template','873c2342-cfde-5db4-9f9f-6e491a5001f7','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_reference_changed_v1_document','2026-10-25 00:00:00',NULL),
('farmer_registry_farmer_profile_changed_v1_template','dfa42fcf-d9f2-5d75-9c11-41ace99c105e','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_registry_farmer_profile_changed_v1_document','2026-11-06 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "template_document_id" = EXCLUDED."template_document_id";

-- The WebSub registration state belongs to the outgestion worker; a re-seed
-- keeps the complete installed topic configuration and worker state. Existing
-- activation/topic settings belong to the environment; do not force-enable a
-- disabled topic or rewrite its registration/checkpoint values during a seed.
INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_registry_farmer_profile_changed_v1_topic','REGISTER','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','dfa42fcf-d9f2-5d75-9c11-41ace99c105e',NULL,'farmer-registry.farmer-profile.changed.v1','Approved farmer changes, for the registries that keep a Farmer reference',TRUE,'2026-11-06 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

-- Until Crop and Livestock subscribe to farmer-registry.farmer-profile.changed.v1
-- (their connector definitions, applied by the operator connector-upgrade), the
-- earlier topic farmer_reference_changed_v1_topic (oan.farmer-reference.changed.v1)
-- is kept active, so the registry publishes the notice on both topics. A deploy of
-- the previous seed switched it off, so it is switched back on here; this is the
-- one intended exception to the rule above. It is deactivated again in the change
-- that follows the receivers' switch.
UPDATE "public"."outgoing_topics" SET "is_active" = TRUE
WHERE "topic_id" = 'farmer_reference_changed_v1_topic' AND NOT "is_active";

-- 3. The answer to Crop's and Livestock's asynchronous search. Crop sends a signed, consented DCI search (POST /dci/async/search);
--    the partner API acknowledges it and publishes the signed answer to the PARTNER topic of the sender's partner
--    id, which the Crop connector receives. A PARTNER topic is not tied to a register or a data model: the answer
--    is built by the same search response template as the synchronous search. The outgestion worker registers the
--    topic at the WebSub hub (PENDING to PROCESSED) without any manual step.
INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_search_response_crop_topic','PARTNER',NULL,NULL,'PARTNER_CROP_SOWN_PARTNER_INTERNAL','farmer-registry.search-response.crop.v1','Async search answers for the Crop registry',TRUE,'2026-12-10 00:00:00','PENDING',0),
('farmer_search_response_livestock_topic','PARTNER',NULL,NULL,'PARTNER_LIVE_STOCK_PARTNER_INTERNAL','farmer-registry.search-response.livestock.v1','Async search answers for the Livestock registry',TRUE,'2026-12-10 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

-- 4. The farmer's profile for Crop. On every approved farmer change outgestion also publishes
--    farmer-registry.farmer-profile.v1: the notice of 2. plus the farmer_reference block of the DCI answer
--    (farmer_registry_farmer_profile_v1.j2), so Crop's ingestion pipeline can add or update the farmer without a
--    search. The notice of 2. stays IDs-only for Livestock. Unlike the search, this notice is not consent-checked
--    per request: it goes to whoever subscribes to the topic at the hub. So the topic is seeded INACTIVE;
--    an operator activates it (UPDATE outgoing_topics SET is_active = TRUE WHERE topic_id =
--    'farmer_registry_farmer_profile_v1_topic') once hub subscriptions are limited to the Crop connector and the
--    ministry has accepted that exposure. A PARTNER topic cannot replace it: those carry answers to a request.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('farmer_registry_farmer_profile_v1_document','farmer_registry_farmer_profile_v1.j2','templates','farmer_registry_farmer_profile_v1.j2','seeder','2026-12-10 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
-- 19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb = uuid5(NAMESPACE_URL, 'urn:oan:data-model:FARMER_REGISTRY_FARMER_PROFILE_V1')
('19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb','FARMER_REGISTRY_FARMER_PROFILE_V1','$.body.message.payload.event_type=>^farmer-registry[.]farmer-profile[.]v1$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('farmer_registry_farmer_profile_v1_template','19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_registry_farmer_profile_v1_document','2026-12-10 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "template_document_id" = EXCLUDED."template_document_id";

INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_registry_farmer_profile_v1_topic','REGISTER','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb',NULL,'farmer-registry.farmer-profile.v1','Approved farmer changes with the farmer profile, for the Crop registry',FALSE,'2026-12-10 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

-- Outgestion runs for the Farmer register only.
UPDATE "public"."g2p_register_definitions" SET "outgest_applicable" = TRUE
WHERE "register_id" = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd' AND NOT "outgest_applicable";
