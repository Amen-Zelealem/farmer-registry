INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('OUT-TMPL-1','c331ba96-ac35-4014-9d13-4ef327f6b79b','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_dci_search_response_document','2026-05-07 04:31:27.828397',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "template_document_id" = EXCLUDED."template_document_id", "created_at" = EXCLUDED."created_at", "updated_at" = EXCLUDED."updated_at";

-- DCI: openg2p_farmer_to_dci.json.j2

INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('farmer_reference_changed_v1_template','873c2342-cfde-5db4-9f9f-6e491a5001f7','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_reference_changed_v1_document','2026-10-25 00:00:00',NULL),
('farmer_registry_farmer_profile_changed_v1_template','dfa42fcf-d9f2-5d75-9c11-41ace99c105e','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_registry_farmer_profile_changed_v1_document','2026-11-06 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "template_document_id" = EXCLUDED."template_document_id";

INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('farmer_registry_farmer_profile_v1_template','19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_registry_farmer_profile_v1_document','2026-12-10 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "data_model_id" = EXCLUDED."data_model_id", "register_id" = EXCLUDED."register_id", "template_document_id" = EXCLUDED."template_document_id";
