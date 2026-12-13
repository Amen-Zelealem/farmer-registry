-- Service-account approver for the dedup service's Fayda change requests
-- (ingestion_pipeline/nidp_ingest.py). It is listed on these sections' change requests, as the
-- NRLAIS approver is on lands; the service only decides the tasks of its own change requests.
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('nidp-approver:' || s.id::text)::uuid::text, s.id, 'expression',
       '{"logic": {"if": [{"in": [{"var": "section_mnemonic"},
                                  ["farmer_personal_details", "farmer_identity", "farmer_header", "farmer_photo"]]},
                          ["service-account-nidp-approver"], []]}}'::json,
       'approver', FALSE, NOW(), NOW()
FROM public.approval_stage s JOIN public.approval_policy p ON p.id = s.policy_id
WHERE p.policy_key = 'registry.change_request.farmer.default'
ON CONFLICT (id) DO NOTHING;
