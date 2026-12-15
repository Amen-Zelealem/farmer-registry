-- g2p_register_ui_tabs: the definitions as they are.
-- Edit the rows here. Every seed run upserts them, so an edit reaches existing
-- databases; removing a row also needs its id in data_migrations/22_retired_rows.sql.
INSERT INTO "public"."g2p_register_ui_tabs" ("tab_id","register_id","tab_label","tab_order","is_active") VALUES
('household_household_tab','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab',1,TRUE),
('household_farmer_tab','9055ab43-c85d-4833-bd00-ca657bb72644','household_farmer_tab',2,TRUE),
('farmer_farmer_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab',0,TRUE),
('farmer_household_link_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_household_link_tab',2,TRUE),
('farmer_membership_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_memberships_tab',10,TRUE),
('farmer_land_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_lands_tab',15,TRUE),
('farmer_crop_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_crops_tab',20,TRUE),
('farmer_livestock_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_livestocks_tab',25,TRUE),
('farmer_farm_input_tab','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farm_inputs_tab',30,TRUE),
('farmer_tab_enumerator','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_tab_enumerator',40,TRUE)
ON CONFLICT ("tab_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order", "is_active" = EXCLUDED."is_active";
