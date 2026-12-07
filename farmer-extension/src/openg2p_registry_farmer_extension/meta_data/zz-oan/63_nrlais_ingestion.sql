-- NRLAIS land data from oan-land-api-integration, through the Partner API.
--
-- The service posts each farmer's NRLAIS land (or location) update as
--
--   POST /partner/ingest_data?data_model=NRLAIS_LAND_UPDATE
--   {"header":  {"message_id": ..., "sender_id": "nrlais-land-partner", "signature": ...,
--                "signature_algorithm": "RS256"},
--    "message": {"payload": {"farmer_internal_record_id": ..., "section_id": ..., "rows": [...]}}}
--
-- The platform's pipeline only adds new records, so this model has no semantic
-- pattern or template: the extension (nrlais/ingest.py) checks the signature and
-- the message, and turns it into a change request that goes to AWE, where
-- nrlais-approver decides it (awe_meta_data/zz-oan/61_nrlais_approver.sql).
-- The answer is the platform's plain response; its correlation id is the change
-- request id. The data model's pattern takes only the NRLAIS partner.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('nrlais_land_update','NRLAIS_LAND_UPDATE','$.body.header.sender_id=>^nrlais-land-partner$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO UPDATE SET "data_model_mnemonic" = EXCLUDED."data_model_mnemonic", "pattern_for_data_model" = EXCLUDED."pattern_for_data_model", "response_template_document_id" = EXCLUDED."response_template_document_id", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('nrlais_land_update_key_path','nrlais_land_update','$.body.header.message_id','$.body.header.sender_id','$.body.header.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";
