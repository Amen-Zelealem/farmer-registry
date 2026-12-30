-- A changed Fayda ID resets the farmer's Fayda status, on approved farmers and pending intakes.
--
-- The status (fayda_validated, fayda_response, the ID statuses) describes the ID that was
-- checked. When the FAN, FIN or RID changes in any way (a staff edit, an approved change
-- request, a Pula update, a direct database update), the status no longer applies: it is
-- cleared and fayda_response becomes ID_CHANGED while any ID remains. If the change removes
-- the last ID, the response and enrichment status are cleared instead. The registry's recheck
-- task (fayda_recheck.py) then asks NIDP again within a minute for an ID that remains; if NIDP
-- gives no usable answer, the national ID dedup service retries the farmer as usual.
--
-- An update that also writes the status is a Fayda check itself (the dedup service writing a
-- pending farmer, the recheck task) and is left alone while an ID remains. A FAN from an approved
-- Fayda change request does reset the status; the recheck then finds the same FAN valid and
-- changes nothing else, at the cost of one more NIDP call.
CREATE OR REPLACE FUNCTION public.oan_fayda_id_changed() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  fan_changed boolean := regexp_replace(coalesce(NEW.foundational_id, ''), '\s', '', 'g')
                         IS DISTINCT FROM regexp_replace(coalesce(OLD.foundational_id, ''), '\s', '', 'g');
  fin_changed boolean := regexp_replace(coalesce(NEW.fin, ''), '\s', '', 'g')
                         IS DISTINCT FROM regexp_replace(coalesce(OLD.fin, ''), '\s', '', 'g');
  rid_changed boolean := regexp_replace(coalesce(NEW.rid, ''), '\s', '', 'g')
                         IS DISTINCT FROM regexp_replace(coalesce(OLD.rid, ''), '\s', '', 'g');
BEGIN
  IF NOT (fan_changed OR fin_changed OR rid_changed) THEN
    RETURN NEW;
  END IF;
  IF regexp_replace(coalesce(NEW.foundational_id, ''), '\s', '', 'g') = ''
     AND regexp_replace(coalesce(NEW.fin, ''), '\s', '', 'g') = ''
     AND regexp_replace(coalesce(NEW.rid, ''), '\s', '', 'g') = '' THEN
    NEW.fayda_validated := NULL;
    NEW.fayda_response := NULL;
    NEW.enrichment_status := NULL;
    NEW.enrichment_remark := 'Fayda: no ID to check';
  ELSE
    IF NEW.fayda_validated IS DISTINCT FROM OLD.fayda_validated
       OR NEW.fayda_response IS DISTINCT FROM OLD.fayda_response
       OR NEW.enrichment_remark IS DISTINCT FROM OLD.enrichment_remark THEN
      RETURN NEW;
    END IF;
    NEW.fayda_validated := NULL;
    NEW.fayda_response := 'ID_CHANGED';
    NEW.enrichment_status := 'PENDING';
    NEW.enrichment_remark := 'Fayda: ID changed, to be checked';
  END IF;
  IF fan_changed THEN
    NEW.foundational_id_status := NULL;
    NEW.foundational_id_description := NULL;
    NEW.foundational_id_expiry_date := NULL;
  END IF;
  IF fin_changed THEN
    NEW.fin_status := NULL;
    NEW.fin_description := NULL;
    NEW.fin_expiry_date := NULL;
  END IF;
  IF rid_changed THEN
    NEW.rid_status := NULL;
    NEW.rid_description := NULL;
    NEW.rid_expiry_date := NULL;
    NEW.rid_validated := NULL;
    NEW.rid_response := NULL;
  END IF;
  RETURN NEW;
END $$;

-- Older runs marked a removed last ID as changed. It cannot be rechecked, and
-- is restored to the same empty status as a farmer who has never had an ID.
DO $$
DECLARE
  t text;
  needed text[] := ARRAY['foundational_id', 'fin', 'rid', 'fayda_response', 'enrichment_status', 'enrichment_remark'];
BEGIN
  FOREACH t IN ARRAY ARRAY['g2p_register_farmers', 'g2p_intake_form_farmers'] LOOP
    IF (SELECT count(*) FROM information_schema.columns
         WHERE table_schema = current_schema() AND table_name = t AND column_name = ANY(needed))
       = array_length(needed, 1) THEN
      EXECUTE format(
        'UPDATE %I SET fayda_response = NULL, enrichment_status = NULL, enrichment_remark = %L '
        'WHERE fayda_response = %L '
        'AND regexp_replace(coalesce(foundational_id, %L), %L, %L, %L) = %L '
        'AND regexp_replace(coalesce(fin, %L), %L, %L, %L) = %L '
        'AND regexp_replace(coalesce(rid, %L), %L, %L, %L) = %L',
        t, 'Fayda: no ID to check', 'ID_CHANGED', '', '\s', '', 'g', '',
        '', '\s', '', 'g', '', '', '\s', '', 'g', '');
    END IF;
  END LOOP;
END $$;

-- Only on a table that has every column the function uses (a database not yet migrated to
-- the current fields gets it when the staff API next starts).
DO $$
DECLARE
  t text;
  needed text[] := ARRAY['foundational_id', 'fin', 'rid', 'fayda_validated', 'fayda_response',
                         'enrichment_status', 'enrichment_remark',
                         'foundational_id_status', 'foundational_id_description', 'foundational_id_expiry_date',
                         'fin_status', 'fin_description', 'fin_expiry_date',
                         'rid_status', 'rid_description', 'rid_expiry_date', 'rid_validated', 'rid_response'];
BEGIN
  FOREACH t IN ARRAY ARRAY['g2p_register_farmers', 'g2p_intake_form_farmers'] LOOP
    IF (SELECT count(*) FROM information_schema.columns
         WHERE table_schema = current_schema() AND table_name = t AND column_name = ANY(needed))
       = array_length(needed, 1) THEN
      EXECUTE format('DROP TRIGGER IF EXISTS oan_fayda_id_changed ON %I', t);
      EXECUTE format('CREATE TRIGGER oan_fayda_id_changed BEFORE UPDATE ON %I '
                     'FOR EACH ROW EXECUTE FUNCTION public.oan_fayda_id_changed()', t);
    ELSE
      RAISE NOTICE 'oan_fayda_id_changed: % lacks Fayda columns; trigger not created', t;
    END IF;
  END LOOP;
END $$;
