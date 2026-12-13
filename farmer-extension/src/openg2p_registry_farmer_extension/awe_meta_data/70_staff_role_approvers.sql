-- Staff roles approve, as the OpenG2P registry roles describe: the validator of a
-- record verifies it (stage 1) and the Data Supervisor approves the verified
-- record (stage 2). A Keycloak client role grants nothing in the approval
-- workflow engine by itself: AWE assigns a stage's tasks only to the users its
-- approver rules resolve. These `role` rules make AWE assign each stage to the
-- users who hold the role on this registry's staff portal client, looked up when
-- the stage starts (the engine's awe-admin-resolver service account reads them).
--
--   change requests:    Data Validator, then Data Supervisor
--   intake submissions: Intake Validator, then Data Supervisor
--
-- The named officer and admin rules stay; a stage still completes on one decision
-- (any-n, 1). Insert-only: stages, policies and other rules are not changed, and
-- tasks already open keep the approvers they were given when their stage started.
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT v.id,s.id,'role',v.rule_value::json,'approver',FALSE,NOW(),NOW()
FROM (VALUES
('ea71efed-7b8c-537c-ae1d-cb8327fdb6fd','registry.change_request.farmer.default',1,'{"role": "Data Validator", "client": "farmer-registry-staff-portal"}'),
('f34cbf35-6383-5144-a2dd-c9cf00c2efd6','registry.change_request.farmer.default',2,'{"role": "Data Supervisor", "client": "farmer-registry-staff-portal"}'),
('fc7a51a2-5dd9-50a6-ab13-378ff809e731','registry.change_request.household.default',1,'{"role": "Data Validator", "client": "farmer-registry-staff-portal"}'),
('edb7094f-3822-5289-a61f-981faea658e9','registry.change_request.household.default',2,'{"role": "Data Supervisor", "client": "farmer-registry-staff-portal"}'),
('e4ffd119-cf14-5bbd-bb54-20d3c12d8060','registry.intake_form.farmer.default',1,'{"role": "Intake Validator", "client": "farmer-registry-staff-portal"}'),
('905514ed-b946-5940-8c55-794498a27ef9','registry.intake_form.farmer.default',2,'{"role": "Data Supervisor", "client": "farmer-registry-staff-portal"}'),
('46bb5d56-1568-5d6c-a8f9-7a00dc565b55','registry.intake_form.household.default',1,'{"role": "Intake Validator", "client": "farmer-registry-staff-portal"}'),
('c107bba0-a4f9-5200-9eb6-64b499e78306','registry.intake_form.household.default',2,'{"role": "Data Supervisor", "client": "farmer-registry-staff-portal"}')) AS v(id,policy_key,stage_order,rule_value)
JOIN public.approval_policy p ON p.policy_key=v.policy_key AND p.version=1
JOIN public.approval_stage s ON s.policy_id=p.id AND s.stage_order=v.stage_order
WHERE NOT EXISTS (SELECT 1 FROM public.approver_rule r WHERE r.stage_id=s.id AND r.rule_type='role' AND r.rule_value::text=v.rule_value)
ON CONFLICT (id) DO NOTHING;
