INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('IN-TMPL-1','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','c331ba96-ac35-4014-9d13-4ef327f6b79b','1f997c2f-f768-4224-96a9-f60938224dda','FALSE','2026-05-07 04:31:27.828397',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required", "created_at" = EXCLUDED."created_at", "updated_at" = EXCLUDED."updated_at";

-- DCI: dci_to_openg2p_farmer.json.j2

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('odk_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','odk_to_farmer_intake','odk_to_farmer_intake_document',FALSE,'2026-10-25 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('file_import_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','file_import_to_farmer_intake','file_import_to_farmer_intake_document','FALSE','2026-11-12 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET
    "register_id" = EXCLUDED."register_id",
    "data_model_id" = EXCLUDED."data_model_id",
    "template_document_id" = EXCLUDED."template_document_id",
    "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('pula_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','pula_to_farmer_intake','pula_to_farmer_intake_document',FALSE,'2026-11-11 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('imported_records_to_farmer_intake_template','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','imported_records_to_farmer_intake','imported_records_to_farmer_intake_document',FALSE,'2026-12-14 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "data_model_id" = EXCLUDED."data_model_id", "template_document_id" = EXCLUDED."template_document_id", "jsonld_expansion_required" = EXCLUDED."jsonld_expansion_required";
