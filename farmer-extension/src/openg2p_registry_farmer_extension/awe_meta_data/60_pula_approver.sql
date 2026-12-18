-- Service-account approver for Pula intakes/change requests (import_source = PULA).
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('pula-approver:' || s.id::text)::uuid::text, s.id, 'expression',
       '{"logic": {"if": [{"==": [{"var": "import_source"}, "PULA"]}, ["service-account-pula-approver"], []]}}'::json,
       'approver', FALSE, NOW(), NOW()
FROM public.approval_stage s JOIN public.approval_policy p ON p.id = s.policy_id
WHERE p.policy_key IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default',
                       'registry.intake_form.farmer.validator-supervisor', 'registry.change_request.farmer.validator-supervisor')
ON CONFLICT (id) DO NOTHING;
