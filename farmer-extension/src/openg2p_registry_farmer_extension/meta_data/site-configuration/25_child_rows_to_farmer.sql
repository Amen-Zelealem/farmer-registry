-- Crop, livestock and farm-input rows belong to the farmer, not to a land: their
-- master register is Farmer (g2p_register_definitions.sql). Rows saved while
-- the land was their parent point at that land. Each such row moves to the
-- land's farmer. Which land it was on is not recorded for now.
--
-- Registered rows: the land's own link is its farmer. Intake rows (forms not
-- approved yet): the farmer is the one on the same form. History rows are left
-- as they were saved.
--
-- Only rows whose link is still a land are moved, so a replay finds nothing to
-- move and changes nothing; a fresh database has no such rows. A table that
-- does not exist yet is skipped.
DO $child_rows_to_farmer$
DECLARE
  child text;
  moved bigint;
BEGIN
  FOREACH child IN ARRAY ARRAY['crops', 'livestocks', 'farm_inputs'] LOOP

    IF to_regclass('public.g2p_register_' || child) IS NOT NULL
       AND to_regclass('public.g2p_register_lands') IS NOT NULL THEN
      EXECUTE format(
        'UPDATE public.%I c
            SET link_internal_record_id = l.link_internal_record_id
           FROM public.g2p_register_lands l
          WHERE c.link_internal_record_id = l.internal_record_id
            AND l.link_internal_record_id IS NOT NULL',
        'g2p_register_' || child);
      GET DIAGNOSTICS moved = ROW_COUNT;
      IF moved > 0 THEN
        RAISE NOTICE 'Moved % % rows from their land to its farmer', moved, child;
      END IF;
    END IF;

    IF to_regclass('public.g2p_intake_form_' || child) IS NOT NULL
       AND to_regclass('public.g2p_intake_form_lands') IS NOT NULL
       AND to_regclass('public.g2p_intake_form_farmers') IS NOT NULL THEN
      EXECUTE format(
        'UPDATE public.%I c
            SET link_internal_record_id = f.internal_record_id
           FROM public.g2p_intake_form_lands l
           JOIN public.g2p_intake_form_farmers f ON f.submission_id = l.submission_id
          WHERE c.submission_id = l.submission_id
            AND c.link_internal_record_id = l.internal_record_id',
        'g2p_intake_form_' || child);
      GET DIAGNOSTICS moved = ROW_COUNT;
      IF moved > 0 THEN
        RAISE NOTICE 'Moved % intake % rows from their land to the form''s farmer', moved, child;
      END IF;
    END IF;

  END LOOP;
END $child_rows_to_farmer$;
