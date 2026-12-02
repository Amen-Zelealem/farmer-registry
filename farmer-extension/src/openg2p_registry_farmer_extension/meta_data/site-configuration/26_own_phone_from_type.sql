-- Phone rows saved before "Has personal phone" was asked on each number
-- (register_domain/fields.py, FarmerPhone.is_own_phone) get the answer their
-- type gives: a primary or secondary number is the farmer's own, an "other"
-- number is someone else's (the ODK form asks for it when the farmer has no
-- personal phone). The farmer's has_personal_phone already follows the same
-- rule (derivations.is_own_phone), so it does not change.
--
-- Registered rows and intake rows (forms not approved yet) are filled; history
-- rows are left as they were saved. Only rows with no answer and a known type
-- are touched, so a replay changes nothing and a staff answer is never
-- overwritten. A table that does not exist yet is skipped.
DO $own_phone_from_type$
DECLARE
  phones text;
  filled bigint;
BEGIN
  FOREACH phones IN ARRAY ARRAY['g2p_register_farmer_phones', 'g2p_intake_form_farmer_phones'] LOOP
    IF to_regclass('public.' || phones) IS NOT NULL
       AND EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = 'public' AND table_name = phones AND column_name = 'is_own_phone') THEN
      EXECUTE format(
        'UPDATE public.%I
            SET is_own_phone = upper(phone_type) IN (''PRIMARY'', ''SECONDARY'')
          WHERE is_own_phone IS NULL
            AND upper(phone_type) IN (''PRIMARY'', ''SECONDARY'', ''OTHER'')', phones);
      GET DIAGNOSTICS filled = ROW_COUNT;
      IF filled > 0 THEN
        RAISE NOTICE 'Has personal phone filled from the phone type on % % rows', filled, phones;
      END IF;
    END IF;
  END LOOP;
END $own_phone_from_type$;
