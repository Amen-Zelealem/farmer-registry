-- Partner API data model for NRLAIS land change requests (ingestion_pipeline/nrlais_ingest.py).
-- The message is DCI-shaped: "signature", "header" and "message", with the one
-- record in message.search_response[0].data.reg_records[0]. It keeps its own data
-- model because the DCI one does not verify signatures. The rows are upserted, so
-- a registry seeded with the earlier message.payload shape moves to this one.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('nrlais_land_update','NRLAIS_LAND_UPDATE','$.body.header.sender_id=>^nrlais-land-partner$',NULL,TRUE)
ON CONFLICT ("data_model_id") DO NOTHING;

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('nrlais_land_update_key_path','nrlais_land_update','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload";
