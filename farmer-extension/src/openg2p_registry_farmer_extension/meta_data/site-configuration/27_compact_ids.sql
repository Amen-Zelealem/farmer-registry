-- Fayda ID (foundational_id) and Fayda registration ID (rid) without whitespace.
--
-- Partners find a farmer by these IDs with an exact match (the partner API's UIN / FAN / FIN and
-- RID types, helm values REGISTRY_PARTNER_API_DCI_ID_TYPE_COLUMNS), so "1234 5678 9012 3456"
-- would never be found by 1234567890123456. Every channel now stores them without whitespace
-- (the form's patterns, ODK and file import strip it, the inbound DCI template too); this moves
-- the rows written before that. An ID that was only whitespace becomes NULL.
--
-- A data migration, not configuration (README "Data migrations in the metadata layer"): it only
-- touches values that contain whitespace, so a second run changes nothing. History rows are left
-- as they were recorded; partners search the register.
--
-- It then reports (NOTICE, never an error) Fayda IDs and RIDs that more than one non-archived
-- farmer holds: new saves refuse a shared ID (form_integrity.check_fayda_id_unique /
-- check_rid_unique), existing ones are left for the registry team to resolve.
DO $compact_ids$
DECLARE
  target record;
  changed bigint;
  shared bigint;
BEGIN
  FOR target IN
    SELECT c.table_name, c.column_name
    FROM information_schema.columns c
    WHERE c.table_schema = 'public'
      AND c.column_name IN ('foundational_id', 'rid')
      AND c.table_name IN ('g2p_register_farmers', 'g2p_intake_form_farmers',
                           'g2p_register_household_members', 'g2p_intake_form_household_members')
    ORDER BY c.table_name, c.column_name
  LOOP
    EXECUTE format(
      'UPDATE public.%I SET %I = NULLIF(regexp_replace(%I, ''\s'', '''', ''g''), '''') WHERE %I ~ ''\s''',
      target.table_name, target.column_name, target.column_name, target.column_name);
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed > 0 THEN
      RAISE NOTICE 'compact_ids: % %.% value(s) had whitespace and were compacted',
        changed, target.table_name, target.column_name;
    END IF;
  END LOOP;

  IF to_regclass('public.g2p_register_farmers') IS NOT NULL THEN
    FOR target IN SELECT unnest(ARRAY['foundational_id', 'rid']) AS column_name LOOP
      IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
                 AND table_name = 'g2p_register_farmers' AND column_name = target.column_name) THEN
        EXECUTE format(
          'SELECT count(*) FROM (SELECT %I FROM public.g2p_register_farmers
             WHERE %I IS NOT NULL AND record_status <> ''ARCHIVED'' GROUP BY %I HAVING count(*) > 1) shared',
          target.column_name, target.column_name, target.column_name) INTO shared;
        IF shared > 0 THEN
          RAISE NOTICE 'compact_ids: % % value(s) are held by more than one farmer; new saves refuse them, resolve the existing ones',
            shared, target.column_name;
        END IF;
      END IF;
    END LOOP;
  END IF;
END;
$compact_ids$;
