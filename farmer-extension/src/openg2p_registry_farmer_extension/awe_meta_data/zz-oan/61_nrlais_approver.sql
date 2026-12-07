-- The NRLAIS approver: a service account (Keycloak client nrlais-approver) that
-- oan-land-api-integration uses to decide the change requests it writes for
-- NRLAIS land data (plan R4, D1). New farmers' lands are enriched inside the
-- intake and need nothing here; this covers retries and the bulk run.
--
-- Land and location edits are change requests on the farmer policy (the change
-- request's register is the Farmer register, its section the land or location
-- section). On both stages the approver is added for those two sections only.
-- The officers stay on each stage, so a request the approver does not decide
-- waits for a person, exactly as before.
--
-- AWE adds the approver to every land and location change request, including an
-- officer's own; it cannot tell them apart, because the AWE context carries only
-- the section and record. What keeps it to NRLAIS requests is the approver
-- itself: it decides only a request created by its own service's client whose
-- payload has only NRLAIS keys and matches the hash in its ledger, and it never
-- rejects. AWE's json-logic supports "in" (checked on openg2p-awe 1.2.2).
INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('nrlais-approver:' || s.id::text)::uuid::text, s.id, 'expression',
       '{"logic": {"if": [{"in": [{"var": "section_mnemonic"}, ["farmer_lands", "farmer_location"]]},
                          ["service-account-nrlais-approver"], []]}}'::json,
       'approver', FALSE, NOW(), NOW()
FROM public.approval_stage s JOIN public.approval_policy p ON p.id = s.policy_id
WHERE p.policy_key = 'registry.change_request.farmer.default'
ON CONFLICT (id) DO NOTHING;
