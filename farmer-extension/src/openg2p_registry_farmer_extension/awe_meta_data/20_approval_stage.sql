-- OpenG2P native default stages under clean keys; old policies/tasks remain intact.
-- Each stage is satisfied by one decision (any-n, 1): the named officer or admin.
INSERT INTO public.approval_stage (id,policy_id,stage_order,name,mode,mode_value,sla_hours,parallel_group,skip_if,on_empty,on_breach,escalation_rules_json,created_at,updated_at)
SELECT v.id,p.id,v.stage_order,v.name,'any-n',1,CAST(NULL AS integer),CAST(NULL AS integer),'null','block',CAST(NULL AS integer),'null',NOW(),NOW()
FROM (VALUES
('5016cdbc-e2e2-53e2-a45e-eafc1ae9ea87','registry.change_request.farmer.default',1,'Stage 1 officers'),
('3a336a03-a850-5b67-8c56-9700e3c176f8','registry.change_request.farmer.default',2,'Stage 2 officers'),
('f966fa24-f45f-5fa7-8366-a325fdaf06f3','registry.change_request.household.default',1,'Stage 1 officers'),
('c14bd3e5-0b1b-522c-a17e-e9b4cdd6fe03','registry.change_request.household.default',2,'Stage 2 officers'),
('89a739ce-e945-51a4-807c-9c38df6b338f','registry.intake_form.farmer.default',1,'Stage 1 officers'),
('e6ce3511-e5c3-5b14-9be1-e62c5db2c32d','registry.intake_form.farmer.default',2,'Stage 2 officers'),
('56c5efb3-f7cc-58d8-82a2-d17fba6e5ece','registry.intake_form.household.default',1,'Stage 1 officers'),
('d94505a0-e0c4-5dab-8dd3-0073d6878059','registry.intake_form.household.default',2,'Stage 2 officers')) AS v(id,policy_key,stage_order,name)
JOIN public.approval_policy p ON p.policy_key=v.policy_key AND p.version=1
WHERE NOT EXISTS (SELECT 1 FROM public.approval_stage s WHERE s.policy_id=p.id AND s.stage_order=v.stage_order)
ON CONFLICT (id) DO NOTHING;

-- Role-based policies (validator, then data supervisor). Each stage is satisfied by one decision (any-n, 1) from the
-- stage's role or from Operations Administrator on this registry's staff portal client. Self-approval and repeat
-- approvers are allowed. Bound in meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql.
INSERT INTO public.approval_stage (id,policy_id,stage_order,name,mode,mode_value,sla_hours,parallel_group,skip_if,on_empty,on_breach,escalation_rules_json,created_at,updated_at)
SELECT v.id,p.id,v.stage_order,v.name,'any-n',1,CAST(NULL AS integer),CAST(NULL AS integer),'null','block',CAST(NULL AS integer),'null',NOW(),NOW()
FROM (VALUES
('644a5530-af9f-555c-b5f0-4ed54a48d58a','registry.change_request.farmer.validator-supervisor',1,'L1 - Data Validator'),
('e4f61138-63c5-5334-8e37-6f4fec22f58c','registry.change_request.farmer.validator-supervisor',2,'L2 - Data Supervisor'),
('8dc61a33-afdd-58f8-ae10-dc6fe9b6a289','registry.change_request.household.validator-supervisor',1,'L1 - Data Validator'),
('6580743e-2a5f-5f8d-8df6-27b0c18fcf85','registry.change_request.household.validator-supervisor',2,'L2 - Data Supervisor'),
('ce55ddd6-04f1-5ffe-9141-434458255829','registry.intake_form.farmer.validator-supervisor',1,'L1 - Intake Validator'),
('6dbe6105-f0fe-5734-a4e1-097565286c65','registry.intake_form.farmer.validator-supervisor',2,'L2 - Data Supervisor'),
('0ce87107-42e1-5c4a-bdc9-7bd0d234f78c','registry.intake_form.household.validator-supervisor',1,'L1 - Intake Validator'),
('6f2af9be-c1b5-55b3-9f67-c4a44e0ea54f','registry.intake_form.household.validator-supervisor',2,'L2 - Data Supervisor')) AS v(id,policy_key,stage_order,name)
JOIN public.approval_policy p ON p.policy_key=v.policy_key AND p.version=1
WHERE NOT EXISTS (SELECT 1 FROM public.approval_stage s WHERE s.policy_id=p.id AND s.stage_order=v.stage_order)
ON CONFLICT (id) DO NOTHING;
