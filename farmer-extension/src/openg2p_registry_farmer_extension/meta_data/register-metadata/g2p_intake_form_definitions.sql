-- g2p_intake_form_definitions: the definitions as they are.
-- Edit the rows here. Every seed run upserts them, so an edit reaches existing
-- databases; removing a row also needs its id in data_migrations/22_retired_rows.sql.
INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id","form_mnemonic","form_description","number_of_verifications","used_only_in_ingestion_pipeline") VALUES
('2435238a-43be-4547-87a1-711206444afd','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_migration_intake','Farmer registration (Data Migration)',1,TRUE),
('9055ab43-c85d-4833-bd00-ca657bb72650','9055ab43-c85d-4833-bd00-ca657bb72644','household_ingestion_intake','Household registration',1,TRUE),
('a1a4d25a-1cd4-4356-abac-8782382649','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_ingestion_intake','Farmer registration',1,TRUE)
ON CONFLICT ("form_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "form_mnemonic" = EXCLUDED."form_mnemonic", "form_description" = EXCLUDED."form_description", "number_of_verifications" = EXCLUDED."number_of_verifications", "used_only_in_ingestion_pipeline" = EXCLUDED."used_only_in_ingestion_pipeline";
