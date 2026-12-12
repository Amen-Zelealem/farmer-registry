-- Partner API data model for the national ID dedup service's Fayda results on approved
-- farmers (ingestion_pipeline/nidp_ingest.py). The message is {"header", "message"} with the
-- signature in header.signature and the result in message.payload, the RS256 scheme of ODK and
-- Pula. The sender id must be the dedup service's partner id (FARMER_DEDUP_GEN2_PARTNER_ID).
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('nidp_fayda_update','NIDP_FAYDA_UPDATE','$.body.header.sender_id=>^nidp-dedup-partner$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO NOTHING;

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('nidp_fayda_update_key_path','nidp_fayda_update','$.body.header.message_id','$.body.header.sender_id','$.body.header.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload";
