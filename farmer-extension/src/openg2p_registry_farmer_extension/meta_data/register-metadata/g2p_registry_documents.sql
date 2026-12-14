INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('1f0953d4-f0fb-4336-a126-4d0519a74ffc','dci_commons_response.json.j2','templates','dci_commons_response.json.j2','seeder','2026-04-01 00:00:00'),
('1f997c2f-f768-4224-96a9-f60938224dda','dci_to_openg2p_farmer.json.j2','templates','dci_to_openg2p_farmer.json.j2','seeder','2026-04-01 00:00:00'),
('2a8b3c4d-5e6f-7890-abcd-ef1234567890','openg2p_farmer_to_dci.json.j2','templates','openg2p_farmer_to_dci.json.j2','seeder','2026-04-01 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename", "created_by" = EXCLUDED."created_by", "created_at" = EXCLUDED."created_at";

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

-- The template, uploaded by the seed (LOAD_TEMPLATES=true) under its file name.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('odk_to_farmer_intake_document','odk_to_farmer_intake.j2','templates','odk_to_farmer_intake.j2','seeder','2026-10-25 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

-- The template catalogue row; the image carries the file in the templates
-- bucket under the same name.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('file_import_to_farmer_intake_document','farmer_file_import_intake.j2','templates','farmer_file_import_intake.j2','seeder','2026-11-12 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET
    "document_store_id" = EXCLUDED."document_store_id",
    "bucket" = EXCLUDED."bucket",
    "source_filename" = EXCLUDED."source_filename";

INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('pula_to_farmer_intake_document','pula_to_farmer_intake.j2','templates','pula_to_farmer_intake.j2','seeder','2026-11-11 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('imported_records_to_farmer_intake_document','imported_records_to_farmer_intake.j2','templates','imported_records_to_farmer_intake.j2','seeder','2026-12-14 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";
