INSERT INTO "public"."incoming_model_semantic_patterns" (
    "semantic_pattern_id",
    "data_model_id",
    "register_id",
    "intake_form_id",
    "pattern_for_register",
    "pattern_for_intake_form",
    "key_path_for_business_payload",
    "raw_payload_enricher_class"
) VALUES (
    '9e576feb-164c-43b4-a3fb-f8de9e6bb7ce',
    'c331ba96-ac35-4014-9d13-4ef327f6b79b',
    'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd',
    'a1a4d25a-1cd4-4356-abac-8782382649',
    '$.body.message.search_response[0].data.reg_type=>^Farmer$',
    '$.body.message.search_response[0].data.reg_record_type=>^Farmer$',
    '$.body.message.search_response[0].data.reg_records[0]',
    'G2PDciFarmerCreateEnricherService'
)
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

-- Every connector submission is a new farmer: Farmer register, Farmer
-- Ingestion Intake form.
INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('odk_to_farmer_intake_pattern','odk_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.payload','OdkToFarmerIntakeEnricher')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

-- The business payload is the flat row; the enricher is the identity pass-through.
INSERT INTO "public"."incoming_model_semantic_patterns" (
    "semantic_pattern_id","data_model_id","register_id","intake_form_id",
    "pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class"
) VALUES
('file_import_to_farmer_intake_pattern','file_import_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649','$.headers.sender_id=>^.+$','$.headers.sender_id=>^NEVER_CLASSIFY$','$.body','G2PPassThroughEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET
    "data_model_id" = EXCLUDED."data_model_id",
    "register_id" = EXCLUDED."register_id",
    "intake_form_id" = EXCLUDED."intake_form_id",
    "pattern_for_register" = EXCLUDED."pattern_for_register",
    "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form",
    "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload",
    "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('pula_to_farmer_intake_pattern','pula_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.search_response[0].data.reg_records[0]','G2PDciFarmerCreateEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

-- ATI Imported Records intakes: the Farmer register's "Farmer registration" intake form, through Pula's enricher.
INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","pattern_for_register","pattern_for_intake_form","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('imported_records_to_farmer_intake_pattern','imported_records_to_farmer_intake','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','a1a4d25a-1cd4-4356-abac-8782382649',NULL,'$.body.header.sender_id=>^.*$','$.body.message.search_response[0].data.reg_records[0]','G2PDciFarmerCreateEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "intake_form_id" = EXCLUDED."intake_form_id", "pattern_for_register" = EXCLUDED."pattern_for_register", "pattern_for_intake_form" = EXCLUDED."pattern_for_intake_form", "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload", "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";
