-- g2p_intake_form_ui_tabs: the definitions as they are.
-- Edit the rows here. Every seed run upserts them, so an edit reaches existing
-- databases; removing a row also needs its id in data_migrations/22_retired_rows.sql.
INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label","tab_order") VALUES
('b447ab26-cef8-4fee-b7d6-b9165c066da3','2435238a-43be-4547-87a1-711206444afd','farmer_migration_intake_tab',10),
('9055ab43-c85d-4833-bd00-ca657bb72651','9055ab43-c85d-4833-bd00-ca657bb72650','household_intake_tab',10),
('a1a4d25a-1cd4-4356-abac-72482721','a1a4d25a-1cd4-4356-abac-8782382649','farmer_intake_tab',10)
ON CONFLICT ("tab_id") DO UPDATE SET "form_id" = EXCLUDED."form_id", "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order";
