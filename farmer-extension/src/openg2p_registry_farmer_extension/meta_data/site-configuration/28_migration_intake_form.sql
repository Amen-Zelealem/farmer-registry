-- Two farmer intake forms: "Farmer registration", the normal form, and "Farmer
-- registration (Data Migration)", the same form with the data migration related
-- fields (farmer_data_migration, 15_sections.sql) at the end, below the documents.
--
-- The migration form copies the normal form's sections, in the same order, so a
-- section added to or removed from the normal form (20_layout.sql) changes both.
-- It runs after the layout and the retired rows (20, 22), the last files that
-- attach or detach intake sections. It saves to the same farmer register. The form
-- and its tab are with the other two (register-metadata/g2p_intake_form_definitions.sql,
-- g2p_intake_form_ui_tabs.sql).

-- The normal form does not show the data migration related fields (attached there before this form).
DELETE FROM "public"."g2p_intake_form_ui_tab_sections"
WHERE "tab_id" = 'a1a4d25a-1cd4-4356-abac-72482721' AND "section_id" = 'farmer_data_migration';

-- The migration form: every section of the normal form, then the data migration related fields.
INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id", "tab_id", "section_id", "section_order")
SELECT 'farmer_migration_intake__' || v.section_id, 'b447ab26-cef8-4fee-b7d6-b9165c066da3', v.section_id, v.section_order
FROM (SELECT "section_id", "section_order" FROM "public"."g2p_intake_form_ui_tab_sections"
      WHERE "tab_id" = 'a1a4d25a-1cd4-4356-abac-72482721'
      UNION ALL
      SELECT 'farmer_data_migration', (SELECT COALESCE(max("section_order"), 0) + 10 FROM "public"."g2p_intake_form_ui_tab_sections"
                                       WHERE "tab_id" = 'a1a4d25a-1cd4-4356-abac-72482721')) v
JOIN "public"."g2p_register_sections" s ON s.section_id = v.section_id
ON CONFLICT ("tab_section_id") DO UPDATE SET
  "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- A section no longer on the normal form leaves the migration form too.
DELETE FROM "public"."g2p_intake_form_ui_tab_sections" m
WHERE m."tab_id" = 'b447ab26-cef8-4fee-b7d6-b9165c066da3'
  AND m."section_id" <> 'farmer_data_migration'
  AND NOT EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections" n
                  WHERE n."tab_id" = 'a1a4d25a-1cd4-4356-abac-72482721' AND n."section_id" = m."section_id");

-- Approval: the same default farmer intake approval as the normal form (55_default_approvals.sql).
INSERT INTO "public"."g2p_registry_awe_policy_configurations" (
    "awe_policy_config_id", "policy_scope", "register_id", "intake_form_id", "section_id",
    "policy_type", "policy_key", "context_field_names")
VALUES ('5e6e0e01-a934-4a02-86eb-d988740fb1da', 'INTAKE_FORM', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd',
        '2435238a-43be-4547-87a1-711206444afd', '', 'registry.intake_form', 'registry.intake_form.farmer.default', 'null')
ON CONFLICT ("awe_policy_config_id") DO UPDATE SET policy_key = EXCLUDED.policy_key, context_field_names = NULL;

-- The name staff see.
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "farmer_migration_intake": "Farmer registration (Data Migration)",
 "farmer_migration_intake_tab": "Farmer intake (Data Migration)"
}'::jsonb)::json
WHERE "language_code" = 'en';
