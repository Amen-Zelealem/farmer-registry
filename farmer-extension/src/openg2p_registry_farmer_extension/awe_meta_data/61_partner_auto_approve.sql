-- Partner changes AWE approves itself, so each one is in AWE's history: every stage of the farmer
-- change-request policy is skipped when the change's change_source (awe_change_source.py) and
-- section are one of these, and AWE approves the request (all_stages_skipped) and calls the
-- registry back, which approves the change request. Any other change goes to the officers.
--   NRLAIS: land changes (nrlais/ingest.py, nrlais/validate.py);
--   NIDP:   the dedup service's Fayda profile values (nidp/ingest.py).
-- Replaces the nrlais-approver and nidp-approver service accounts, whose rules existing
-- databases still hold.
DELETE FROM public.approver_rule r
 USING public.approval_stage s, public.approval_policy p
 WHERE r.stage_id = s.id AND s.policy_id = p.id
   AND p.policy_key = 'registry.change_request.farmer.default'
   AND r.id IN (md5('nrlais-approver:' || s.id::text)::uuid::text,
                md5('nidp-approver:' || s.id::text)::uuid::text);

UPDATE public.approval_stage s
   SET skip_if = '{"or": [
         {"and": [{"==": [{"var": "change_source"}, "NRLAIS"]},
                  {"==": [{"var": "section_mnemonic"}, "farmer_lands"]}]},
         {"and": [{"==": [{"var": "change_source"}, "NIDP"]},
                  {"in": [{"var": "section_mnemonic"},
                          ["farmer_personal_details", "farmer_identity", "farmer_header", "farmer_photo"]]}]}
       ]}'::json,
       updated_at = NOW()
  FROM public.approval_policy p
 WHERE p.id = s.policy_id
   AND p.policy_key IN ('registry.change_request.farmer.default', 'registry.change_request.farmer.validator-supervisor');
