-- Additive compatibility for existing legacy OAN (Gen1) databases, through OAN's native
-- extension migration hook. Existing values, identifiers and checkpoints stay.
DO $native_compat$
DECLARE prefix text; total text; child text;
BEGIN
  IF to_regclass('public.outgoing_topics') IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='outgoing_topics' AND column_name='topic_type') THEN
      -- Legacy topics were register-scoped. Refuse ambiguous source rows rather
      -- than inventing a partner-topic classification.
      IF EXISTS (SELECT 1 FROM public.outgoing_topics WHERE register_id IS NULL) THEN
        RAISE EXCEPTION 'Legacy outgoing topics require an explicit register/partner migration';
      END IF;
      -- A column default fills old tuples without firing row-update triggers.
      ALTER TABLE public.outgoing_topics ADD COLUMN IF NOT EXISTS topic_type varchar NOT NULL DEFAULT 'REGISTER';
      ALTER TABLE public.outgoing_topics ALTER COLUMN topic_type DROP DEFAULT;
    END IF;
    ALTER TABLE public.outgoing_topics ADD COLUMN IF NOT EXISTS partner_id varchar;
  END IF;
  FOREACH prefix IN ARRAY ARRAY['g2p_register_', 'g2p_register_history_', 'g2p_intake_form_'] LOOP
    IF to_regclass('public.' || prefix || 'households') IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.%I ADD COLUMN IF NOT EXISTS number_of_elderly_members integer', prefix || 'households');
    END IF;
    IF to_regclass('public.' || prefix || 'household_members') IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.%I ADD COLUMN IF NOT EXISTS is_head boolean', prefix || 'household_members');
      EXECUTE format('ALTER TABLE public.%I ADD COLUMN IF NOT EXISTS relationship_to_the_head varchar', prefix || 'household_members');
    END IF;
    IF to_regclass('public.' || prefix || 'farmers') IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.%I ADD COLUMN IF NOT EXISTS psut varchar(100)', prefix || 'farmers');
    END IF;
    -- A farmer's land totals are kept to 2 decimals (register_domain/fields.py);
    -- they were numeric(16,6), which the farmer list showed as 2.250000.
    FOREACH total IN ARRAY ARRAY['total_land_area', 'total_land_owned_area', 'total_land_rent_area',
                                 'total_land_crop_sharing_area'] LOOP
      IF EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema='public' AND table_name=prefix || 'farmers' AND column_name=total
            AND numeric_scale IS DISTINCT FROM 2) THEN
        EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I TYPE numeric(16,2) USING round(%I, 2)',
                       prefix || 'farmers', total, total);
      END IF;
    END LOOP;
    FOREACH child IN ARRAY ARRAY['crops', 'livestocks'] LOOP
      IF EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema='public' AND table_name=prefix || child AND column_name='disease_type'
            AND data_type IN ('character varying', 'text')) THEN
        EXECUTE format($ddl$
          ALTER TABLE public.%I ALTER COLUMN disease_type TYPE json USING
            CASE WHEN nullif(btrim(disease_type), '') IS NULL THEN NULL
                 ELSE to_json(regexp_split_to_array(btrim(disease_type), '\s*,\s*')) END
        $ddl$, prefix || child);
      END IF;
    END LOOP;
  END LOOP;
  -- Partners find a farmer by the Fayda registration ID (DCI type RID, helm values
  -- REGISTRY_PARTNER_API_DCI_ID_TYPE_COLUMNS), an exact match on rid. Most farmers have none,
  -- so only rows with one are indexed; the search's rid = value uses the partial index.
  IF EXISTS (SELECT 1 FROM information_schema.columns
      WHERE table_schema='public' AND table_name='g2p_register_farmers' AND column_name='rid') THEN
    CREATE INDEX IF NOT EXISTS ix_g2p_register_farmers_rid ON public.g2p_register_farmers (rid) WHERE rid IS NOT NULL;
  END IF;
END;
$native_compat$;
