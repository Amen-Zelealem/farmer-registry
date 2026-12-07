-- The Pula approver: a service account (Keycloak client pula-approver) that
-- oan-pula-integration uses to review Pula records and decide AWE tasks.
--
-- On both stages of the farmer intake and change request policies it is added as
-- an approver when the request's import_source is PULA. The officers stay on each
-- stage, so a record it leaves undecided waits for a person, and every other
-- record resolves to the officers exactly as before. The registry passes
-- import_source to AWE (meta_data/site-configuration/61_pula_ingestion.sql).
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('pula-approver:' || s.id::text)::uuid::text, s.id, 'expression',
       '{"logic": {"if": [{"==": [{"var": "import_source"}, "PULA"]}, ["service-account-pula-approver"], []]}}'::json,
       'approver', FALSE, NOW(), NOW()
FROM public.approval_stage s JOIN public.approval_policy p ON p.id = s.policy_id
WHERE p.policy_key IN ('registry.intake_form.farmer.default', 'registry.change_request.farmer.default')
ON CONFLICT (id) DO NOTHING;
