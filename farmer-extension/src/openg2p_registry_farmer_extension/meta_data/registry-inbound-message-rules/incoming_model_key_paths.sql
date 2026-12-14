INSERT INTO "public"."incoming_model_key_paths" (
    "key_path_id",
    "data_model_id",
    "key_path_for_message_id",
    "key_path_for_sender",
    "key_path_for_signature",
    "key_path_for_signature_payload",
    "is_list",
    "key_path_for_list_elements"
) VALUES (
    '4a5d9a8e-ffef-466a-9d00-d8bd39b0337c',
    'c331ba96-ac35-4014-9d13-4ef327f6b79b',
    '$.body.header.message_id',
    '$.body.header.sender_id',
    '$.body.signature',
    '$.body[''header'',''message'']',
    'FALSE',
    ''
)
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('odk_to_farmer_intake_key_path','odk_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.header.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

INSERT INTO "public"."incoming_model_key_paths" (
    "key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender",
    "key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements"
) VALUES
('file_import_to_farmer_intake_key_path','file_import_to_farmer_intake','$.headers.message_id','$.headers.sender_id','$.headers.signature','$.body','FALSE','')
ON CONFLICT ("key_path_id") DO UPDATE SET
    "data_model_id" = EXCLUDED."data_model_id",
    "key_path_for_message_id" = EXCLUDED."key_path_for_message_id",
    "key_path_for_sender" = EXCLUDED."key_path_for_sender",
    "key_path_for_signature" = EXCLUDED."key_path_for_signature",
    "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload",
    "is_list" = EXCLUDED."is_list",
    "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('nrlais_land_update_key_path','nrlais_land_update','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('pula_to_farmer_intake_key_path','pula_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('nidp_fayda_update_key_path','nidp_fayda_update','$.body.header.message_id','$.body.header.sender_id','$.body.header.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload";

-- ATI Imported Records intakes: the Pula envelope (docs/imported-records-intake.md).
INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('imported_records_to_farmer_intake_key_path','imported_records_to_farmer_intake','$.body.header.message_id','$.body.header.sender_id','$.body.signature','$.body.message',FALSE,'')
ON CONFLICT ("key_path_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "key_path_for_message_id" = EXCLUDED."key_path_for_message_id", "key_path_for_sender" = EXCLUDED."key_path_for_sender", "key_path_for_signature" = EXCLUDED."key_path_for_signature", "key_path_for_signature_payload" = EXCLUDED."key_path_for_signature_payload", "is_list" = EXCLUDED."is_list", "key_path_for_list_elements" = EXCLUDED."key_path_for_list_elements";
