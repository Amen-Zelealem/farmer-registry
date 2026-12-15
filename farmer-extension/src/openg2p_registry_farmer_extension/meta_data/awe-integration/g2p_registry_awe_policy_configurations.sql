-- g2p_registry_awe_policy_configurations: the definitions as they are.
-- Edit the rows here. A new row is inserted on every environment, and the statements below rewrite
-- their rows on every seed.
-- Farmer and Household approvals use the role-based validator-supervisor policies (L1 validator, L2 data supervisor).
-- The policies are managed in AWE; old policies/tasks remain intact.
INSERT INTO "public"."g2p_registry_awe_policy_configurations" (
    "awe_policy_config_id",
    "policy_scope",
    "register_id",
    "intake_form_id",
    "section_id",
    "policy_type",
    "policy_key",
    "context_field_names"
) VALUES
    ('5e6e0e01-a934-4a02-86eb-d988740fb1da', 'INTAKE_FORM', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', '2435238a-43be-4547-87a1-711206444afd', '', 'registry.intake_form', 'registry.intake_form.farmer.validator-supervisor', 'null'),
    ('42bd3bee-990c-43bf-9255-658f37ed14fb', 'REGISTER', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', '', '', 'registry.change_request', 'registry.change_request.farmer.validator-supervisor', 'null'),
    ('ac2587c4-7505-43b7-9f5d-70eefc34b906', 'INTAKE_FORM', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'a1a4d25a-1cd4-4356-abac-8782382649', '', 'registry.intake_form', 'registry.intake_form.farmer.validator-supervisor', 'null'),
    ('b4d9d72c-cdf8-45c9-a37c-f7f86da1df34', 'REGISTER', '9055ab43-c85d-4833-bd00-ca657bb72644', '', '', 'registry.change_request', 'registry.change_request.household.validator-supervisor', 'null'),
    ('d8e9f0a1-b2c3-4567-8901-234567890abc', 'INTAKE_FORM', '9055ab43-c85d-4833-bd00-ca657bb72644', '9055ab43-c85d-4833-bd00-ca657bb72650', '', 'registry.intake_form', 'registry.intake_form.household.validator-supervisor', 'null')
ON CONFLICT ("awe_policy_config_id") DO UPDATE SET
    policy_key=EXCLUDED.policy_key, context_field_names=NULL;

-- The Pula approver rule reads import_source: add it to the policies' context
-- fields, keeping any other field already listed. A no-op once it is there.
UPDATE "public"."g2p_registry_awe_policy_configurations"
SET "context_field_names" = ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                                   THEN "context_field_names"::jsonb ELSE '[]'::jsonb END)
                             || '["import_source"]'::jsonb)::json
WHERE "policy_key" IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default',
                       'registry.intake_form.farmer.validator-supervisor', 'registry.change_request.farmer.validator-supervisor')
  AND NOT ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                 THEN "context_field_names"::jsonb ELSE '[]'::jsonb END) ? 'import_source');

-- 61_partner_auto_approve.sql reads change_source (awe_change_source.py): add it to the farmer
-- change requests' context fields, keeping any other field listed. A no-op once it is there.
UPDATE "public"."g2p_registry_awe_policy_configurations"
SET "context_field_names" = ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                                   THEN "context_field_names"::jsonb ELSE '[]'::jsonb END)
                             || '["change_source"]'::jsonb)::json
WHERE "policy_key" IN ('registry.change_request.farmer.default', 'registry.change_request.farmer.validator-supervisor')
  AND NOT ((CASE WHEN json_typeof("context_field_names"::json) = 'array'
                 THEN "context_field_names"::jsonb ELSE '[]'::jsonb END) ? 'change_source');
