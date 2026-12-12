-- Pula (Mavuno) farmer intakes: one DCI record per signed message, read by
-- G2PDciFarmerCreateEnricherService. Contract: docs/pula-intake.md.
-- Rows are upserted, so every seed run resets them to this file.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('pula_to_farmer_intake','PULA_TO_FARMER_INTAKE','$.body.header.sender_id=>^pula-partner$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('pula_to_farmer_intake_key_path','pula_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('pula_to_farmer_intake_pattern','pula_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.search_response[0].data.reg_records[0]','G2PDciFarmerCreateEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

-- The template, uploaded by the seed (LOAD_TEMPLATES=true) under its file name.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('pula_to_farmer_intake_document','pula_to_farmer_intake.j2','templates','pula_to_farmer_intake.j2','seeder','2026-11-11 00:00:00')
ON CONFLICT ("document_id") DO UPDATE SET "document_store_id" = EXCLUDED."document_store_id", "bucket" = EXCLUDED."bucket", "source_filename" = EXCLUDED."source_filename";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('pula_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','pula_to_farmer_intake','pula_to_farmer_intake_document',FALSE,'2026-11-11 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";

-- The Pula approver rule reads import_source: add it to the policies' context
-- fields, keeping any other field already listed. A no-op once it is there.
UPDATE "public"."g2p_registry_awe_policy_configurations"
SET "context_field_names" = ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                                   THEN "context_field_names"::jsonb ELSE '[]'::jsonb END)
                             || '["import_source"]'::jsonb)::json
WHERE "policy_key" IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default')
  AND NOT ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                 THEN "context_field_names"::jsonb ELSE '[]'::jsonb END) ? 'import_source');
