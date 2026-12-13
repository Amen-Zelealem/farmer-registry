-- Service-account approver for NRLAIS land change requests (ingestion_pipeline/nrlais_ingest.py SECTIONS).
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('nrlais-approver:' || s.id::text)::uuid::text, s.id, 'expression',
       '{"logic": {"if": [{"==": [{"var": "section_mnemonic"}, "farmer_lands"]},
                          ["service-account-nrlais-approver"], []]}}'::json,
       'approver', FALSE, NOW(), NOW()
FROM public.approval_stage s JOIN public.approval_policy p ON p.id = s.policy_id
WHERE p.policy_key = 'registry.change_request.farmer.default'
ON CONFLICT (id) DO NOTHING;
