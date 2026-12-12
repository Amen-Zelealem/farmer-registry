-- Partner API data model for Pula (Mavuno) farmer intakes.
-- The message is DCI-shaped: "signature", "header" and "message", with the one
-- record in message.search_response[0].data.reg_records[0]. The record goes to
-- G2PDciFarmerCreateEnricherService, the enricher every farmer creation uses
-- (ingestion_pipeline/enricher_services/g2p_farmer_enricher_services.py).
-- Pula keeps its own data model for who sent it: it accepts only pula-partner's
-- signature, its template is the only one that takes the connector's intake
-- sections, and the intake's creator follows from it (odk/actor.py). The rows
-- are upserted, so a registry seeded with an earlier version moves to this one.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('pula_to_farmer_intake','PULA_TO_FARMER_INTAKE','$.body.header.sender_id=>^pula-partner$','1f0953d4-f0fb-4336-a126-4d0519a74ffc',TRUE)
ON CONFLICT ("data_model_id") DO NOTHING;

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('pula_to_farmer_intake_key_path','pula_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload";

INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('pula_to_farmer_intake_pattern','pula_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.search_response[0].data.reg_records[0]','G2PDciFarmerCreateEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('pula_to_farmer_intake_document','pula_to_farmer_intake.j2','templates','pula_to_farmer_intake.j2','seeder','2026-11-11 00:00:00')
ON CONFLICT ("document_id") DO NOTHING;

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('pula_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','pula_to_farmer_intake','pula_to_farmer_intake_document',FALSE,'2026-11-11 00:00:00',NULL)
ON CONFLICT ("template_id") DO NOTHING;

-- The Pula approver rule reads import_source: add it to the policies' context
-- fields, keeping any other field already listed. A no-op once it is there.
UPDATE "public"."g2p_registry_awe_policy_configurations"
SET "context_field_names" = ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                                   THEN "context_field_names"::jsonb ELSE '[]'::jsonb END)
                             || '["import_source"]'::jsonb)::json
WHERE "policy_key" IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default')
  AND NOT ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                 THEN "context_field_names"::jsonb ELSE '[]'::jsonb END) ? 'import_source');
