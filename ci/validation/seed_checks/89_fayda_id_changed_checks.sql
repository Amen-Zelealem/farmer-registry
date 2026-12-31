-- The trigger of data migration 67 on both farmer tables: what happens to the Fayda status when an ID
-- changes, is removed, or was never there. Everything here is rolled back.
BEGIN;

DO $$
DECLARE
  t text;
  c text;
  key text;
  got record;
  fan_1 constant text := '1111111111111111';
  fan_2 constant text := '2222222222222222';
  fan_3 constant text := '3333333333333333';
  rid_1 constant text := '11111111111111111111111111111';
  rid_2 constant text := '22222222222222222222222222222';
BEGIN
  FOREACH t IN ARRAY ARRAY['g2p_register_farmers', 'g2p_intake_form_farmers'] LOOP
    -- Only the Fayda columns matter here, so the rows below leave the other required columns empty.
    FOR c IN
      SELECT a.attname FROM pg_attribute a
      WHERE a.attrelid = format('public.%I', t)::regclass AND a.attnum > 0 AND NOT a.attisdropped AND a.attnotnull
        AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = a.attrelid AND i.indisprimary
                        AND a.attnum = ANY (i.indkey))
    LOOP
      EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I DROP NOT NULL', t, c);
    END LOOP;

    FOREACH key IN ARRAY ARRAY['removed', 'draft', 'rid', 'fan', 'empty'] LOOP
      IF t = 'g2p_intake_form_farmers' THEN
        EXECUTE format('INSERT INTO public.%I (internal_record_id, submission_id) VALUES ($1, gen_random_uuid())', t)
          USING 'fayda-check-' || key;
      ELSE
        EXECUTE format('INSERT INTO public.%I (internal_record_id) VALUES ($1)', t) USING 'fayda-check-' || key;
      END IF;
    END LOOP;

    -- Checked farmers: the ID and its status are written together, which the trigger leaves alone.
    EXECUTE format('UPDATE public.%I SET foundational_id = '
                   'CASE internal_record_id WHEN ''fayda-check-fan'' THEN $2 ELSE $1 END, fayda_validated = true, fayda_response = ''PROCESSED'', '
                   'enrichment_status = ''COMPLETED'', enrichment_remark = ''Fayda: verified'' '
                   'WHERE internal_record_id IN (''fayda-check-removed'', ''fayda-check-fan'')', t) USING fan_1, fan_3;
    EXECUTE format('UPDATE public.%I SET rid = $1, fayda_validated = true, fayda_response = ''PROCESSED'', '
                   'enrichment_status = ''COMPLETED'', enrichment_remark = ''Fayda: verified'' '
                   'WHERE internal_record_id = ''fayda-check-rid''', t) USING rid_1;
    EXECUTE format('SELECT count(*) AS n FROM public.%I WHERE internal_record_id LIKE ''fayda-check-%%'' '
                   'AND fayda_response = ''PROCESSED''', t) INTO got;
    IF got.n <> 3 THEN
      RAISE EXCEPTION '%: a Fayda check that writes ID and status together was reset', t;
    END IF;

    EXECUTE format('UPDATE public.%I SET foundational_id = NULL WHERE internal_record_id = ''fayda-check-removed''', t);
    EXECUTE format('UPDATE public.%I SET foundational_id = $1 WHERE internal_record_id = ''fayda-check-fan''', t) USING fan_2;
    EXECUTE format('UPDATE public.%I SET rid = $1 WHERE internal_record_id = ''fayda-check-rid''', t) USING rid_2;
    -- An ID typed into a draft, and an empty one, each saved and then taken out again.
    EXECUTE format('UPDATE public.%I SET foundational_id = $1 WHERE internal_record_id = ''fayda-check-draft''', t) USING fan_1;
    EXECUTE format('UPDATE public.%I SET foundational_id = '''' WHERE internal_record_id = ''fayda-check-empty''', t);
    EXECUTE format('UPDATE public.%I SET foundational_id = NULL '
                   'WHERE internal_record_id IN (''fayda-check-draft'', ''fayda-check-empty'')', t);

    FOR got IN EXECUTE format('SELECT internal_record_id AS id, fayda_validated, fayda_response, enrichment_status '
                              'FROM public.%I WHERE internal_record_id LIKE ''fayda-check-%%''', t) LOOP
      IF got.fayda_validated IS NOT NULL THEN
        RAISE EXCEPTION '%, %: still marked as validated', t, got.id;
      ELSIF got.id IN ('fayda-check-fan', 'fayda-check-rid') THEN
        IF got.fayda_response IS DISTINCT FROM 'ID_CHANGED' OR got.enrichment_status IS DISTINCT FROM 'PENDING' THEN
          RAISE EXCEPTION '%, %: a changed ID did not ask for a new check', t, got.id;
        END IF;
      ELSIF got.fayda_response IS NOT NULL OR got.enrichment_status IS NOT NULL THEN
        RAISE EXCEPTION '%, %: a farmer without an ID has a Fayda response', t, got.id;
      END IF;
    END LOOP;
  END LOOP;
END $$;

ROLLBACK;
