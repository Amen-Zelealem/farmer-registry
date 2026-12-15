-- g2p_register_ui_tab_sections: the definitions as they are.
-- Edit the rows here. Every seed run upserts them, so an edit reaches existing
-- databases; removing a row also needs its id in data_migrations/22_retired_rows.sql.
INSERT INTO "public"."g2p_register_ui_tab_sections" ("tab_section_id","register_id","tab_id","section_id","section_order") VALUES
('beeb3463-cf42-48ec-ba4d-edf4bebf1933','9055ab43-c85d-4833-bd00-ca657bb72644','household_farmer_tab','household_farmer_personal_identification_section_01',10),
('a92a052c-d439-4809-9f30-df1465f667e4','9055ab43-c85d-4833-bd00-ca657bb72644','household_farmer_tab','household_farmer_socio_economic_and_health_section_04',20),
('1870bfd6-b5f9-4193-a65f-2765c7ea672c','9055ab43-c85d-4833-bd00-ca657bb72644','household_farmer_tab','household_farmer_location_section_03',30),
('2e92dcf7-17de-4f38-bddc-e9bd0d3a7081','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab','cd6b6b51-1a12-413f-a20a-a70fa83e0ca1',5),
('household_household_tab__household_information','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab','household_information',10),
('f6ee19da-f32c-4a7b-8f5d-01f7af3edd92','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab','household_computation_score',15),
('c3d4e5f6-a7b8-4901-c234-567890abcdef','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab','household_household_location_section_03',20),
('a8cdc033-0228-425c-bae6-b8063086252c','9055ab43-c85d-4833-bd00-ca657bb72644','household_household_tab','household_household_household_member_section_02',30),
('farmer_crop_tab__farmer_crops','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_crop_tab','farmer_crops',10),
('farmer_farm_input_tab__farmer_farm_inputs','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farm_input_tab','farmer_farm_inputs',10),
('farmer_farmer_tab__farmer_header','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_header',5),
('farmer_farmer_tab__farmer_consent','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_consent',7),
('farmer_farmer_tab__farmer_identity','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_identity',10),
('farmer_farmer_tab__farmer_identity_verification','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_identity_verification',11),
('farmer_farmer_tab__farmer_reference_id','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_reference_id',13),
('farmer_farmer_tab__farmer_personal_details','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_personal_details',12),
('farmer_farmer_tab__farmer_phones','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_phones',14),
('farmer_farmer_tab__farmer_email','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_email',15),
('farmer_farmer_tab__farmer_location','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_location',19),
('farmer_farmer_tab__farmer_socio_economic_health','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_socio_economic_health',20),
('farmer_farmer_tab__farmer_gps_location','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_gps_location',30),
('farmer_farmer_tab__farmer_documents','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_documents',35),
('farmer_farmer_tab__farmer_data_migration','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_farmer_tab','farmer_data_migration',40),
('farmer_household_link_tab__farmer_household_lookup','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_household_link_tab','farmer_household_lookup',1),
('farmer_land_tab__farmer_land_summary','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_land_tab','farmer_land_summary',5),
('farmer_land_tab__farmer_lands','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_land_tab','farmer_lands',10),
('farmer_livestock_tab__farmer_livestock','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_livestock_tab','farmer_livestock',10),
('farmer_membership_tab__farmer_membership','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_membership_tab','farmer_membership',10),
('farmer_tab_enumerator__farmer_enumerator','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','farmer_tab_enumerator','farmer_enumerator',10)
ON CONFLICT ("tab_section_id") DO UPDATE SET "register_id" = EXCLUDED."register_id", "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";
