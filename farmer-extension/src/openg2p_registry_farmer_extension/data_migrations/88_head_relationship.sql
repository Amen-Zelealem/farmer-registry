-- Household heads saved before the head kept its relationship
-- (g2p_register_domain_service_household_member.py) have none: they get Head,
-- as the ODK form and every head saved since keep it.
--
-- Registered rows and intake rows (forms not approved yet) are filled; history
-- rows are left as they were saved. Only a head with no relationship is
-- touched, so a replay changes nothing. A table that does not exist yet is skipped.
DO $head_relationship$
DECLARE
  members text;
  filled bigint;
BEGIN
  FOREACH members IN ARRAY ARRAY['g2p_register_household_members', 'g2p_intake_form_household_members'] LOOP
    IF to_regclass('public.' || members) IS NOT NULL THEN
      EXECUTE format(
        'UPDATE public.%I
            SET relationship_to_the_head = ''Head''
          WHERE is_head IS TRUE
            AND nullif(btrim(relationship_to_the_head), '''') IS NULL', members);
      GET DIAGNOSTICS filled = ROW_COUNT;
      IF filled > 0 THEN
        RAISE NOTICE 'Relationship Head given to % household heads in %', filled, members;
      END IF;
    END IF;
  END LOOP;
END $head_relationship$;
