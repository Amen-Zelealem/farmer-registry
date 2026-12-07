-- Pula (Mavuno) farmers from oan-pula-integration become Farmer intakes.
--
-- The connector validates Pula's payload, maps it onto this form's sections and
-- posts each farmer to the Partner API as
--
--   POST /partner/ingest_data?data_model=PULA_TO_FARMER_INTAKE
--   {"header":  {"message_id": ..., "sender_id": "pula-partner", "signature": ...,
--                "signature_algorithm": "RS256"},
--    "message": {"payload": {"pula_id": ..., "head_pula_id": ..., "actor": ...,
--                            "sections": {<section mnemonic>: [rows]}}}}
--
-- As for ODK (60_odk_ingestion.sql), OAN checks the signature and accepts each
-- message id once (odk/ingest.py). The Pula enricher (PulaToFarmerIntakeEnricher,
-- pula/enricher.py) stores the embedded files, gives each land its id and finds
-- an additional farmer's household; pula_to_farmer_intake.j2 hands the sections to
-- the worker, and the intake goes for approval, where the Pula approver takes it
-- (awe_meta_data/zz-oan/60_pula_approver.sql). The data model's pattern takes only
-- the Pula partner. Every row is upserted on its fixed id, so a re-run changes nothing.

INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
-- The DCI commons response template answers the connector.
('pula_to_farmer_intake','PULA_TO_FARMER_INTAKE','$.body.header.sender_id=>^pula-partner$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('pula_to_farmer_intake_key_path','pula_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.header.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

-- Every connector submission is a new farmer: Farmer register, Farmer
-- Ingestion Intake form.
INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('pula_to_farmer_intake_pattern','pula_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.payload','PulaToFarmerIntakeEnricher')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

-- The template, uploaded by the seed (LOAD_TEMPLATES=true) under its file name.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('pula_to_farmer_intake_document','pula_to_farmer_intake.j2','templates','pula_to_farmer_intake.j2','seeder','2026-11-11 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('pula_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','pula_to_farmer_intake','pula_to_farmer_intake_document',FALSE,'2026-11-11 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";

-- The Pula approver's AWE rule matches on import_source, so the registry passes it.
UPDATE "public"."g2p_registry_awe_policy_configurations" SET "context_field_names" = '["import_source"]'::json
WHERE "policy_key" IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default');
