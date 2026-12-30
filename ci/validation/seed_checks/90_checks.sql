-- Fail loudly when the OAN layer did not apply. The farmer seed runs psql with
-- ON_ERROR_STOP=0, so a derivation that matched nothing (an upstream section
-- renamed or reshaped) would otherwise pass silently. This raises an ERROR in
-- the seed log naming what is missing; the OAN entrypoint then runs this file
-- once more with ON_ERROR_STOP=1, so a failed check fails the seed job.

-- The OAN-owned sections, by id (10, 12, 15 and 18_*.sql). Session-local.
CREATE OR REPLACE FUNCTION pg_temp.oan_section_ids() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY[
    'farmer_identity', 'farmer_identity_verification', 'farmer_personal_details',
    'farmer_socio_economic_health', 'farmer_location', 'farmer_photo', 'farmer_phones', 'farmer_documents',
    'farmer_household_lookup', 'household_information', 'farmer_membership', 'farmer_lands',
    'farmer_land_summary', 'farmer_crops', 'farmer_crops_intake', 'farmer_livestock', 'farmer_livestock_intake',
    'farmer_farm_inputs', 'farmer_farm_inputs_intake', 'farmer_enumerator', 'farmer_email',
    'farmer_data_migration', 'farmer_consent', 'farmer_reference_id', 'farmer_gps_location',
    'household_other_farmers', 'farmer_ids', 'farmer_import_information']
$$;

-- Only sections attached to a record or intake tab are staff-visible. Old
-- section rows can remain after an upgrade without representing a live form.
CREATE OR REPLACE FUNCTION pg_temp.oan_used_sections() RETURNS SETOF text LANGUAGE sql STABLE AS $$
  SELECT section_id FROM public.g2p_register_ui_tab_sections
  UNION
  SELECT section_id FROM public.g2p_intake_form_ui_tab_sections
$$;

-- Names: an OAN section's id, mnemonic and UI section-id are one string; an
-- OAN attachment is <tab_id>__<section_id> on a register tab and
-- farmer_intake__ / household_intake__<section_id> on an intake form
-- (register-metadata/g2p_register_ui_tab_sections.sql); and no OAN row keeps the retired "oan_" prefix
-- (22_retired_rows.sql removes the known ones).
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(id, ', ') INTO found FROM (
    SELECT 'section ' || section_id AS id FROM "public"."g2p_register_sections" WHERE section_id LIKE 'oan\_%'
    UNION ALL SELECT 'register tab ' || tab_id FROM "public"."g2p_register_ui_tabs" WHERE tab_id LIKE 'oan\_%'
    UNION ALL SELECT 'register attachment ' || tab_section_id FROM "public"."g2p_register_ui_tab_sections"
              WHERE tab_section_id LIKE 'oan\_%' OR section_id LIKE 'oan\_%'
    UNION ALL SELECT 'intake attachment ' || tab_section_id FROM "public"."g2p_intake_form_ui_tab_sections"
              WHERE tab_section_id LIKE 'oan\_%' OR section_id LIKE 'oan\_%') o;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'OAN rows under retired oan_ ids remain (add them to 22_retired_rows.sql): %', found;
  END IF;

  -- Data saved under a retired section id would be invisible on the forms;
  -- 21_renamed_section_data.sql moves it to the current id.
  SELECT string_agg(id, ', ') INTO found FROM (
    SELECT 'record documents under ' || section_id AS id FROM "public"."g2p_register_section_documents"
    WHERE section_id LIKE 'oan\_%' GROUP BY section_id
    UNION ALL SELECT 'intake documents under ' || section_id FROM "public"."g2p_intake_section_documents"
    WHERE section_id LIKE 'oan\_%' GROUP BY section_id
    UNION ALL SELECT 'change requests under ' || section_id FROM "public"."g2p_register_change_requests"
    WHERE section_id LIKE 'oan\_%' GROUP BY section_id) o;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Data under retired oan_ section ids remains (add the id to 21_renamed_section_data.sql): %', found;
  END IF;

  SELECT string_agg(e.section_id, ', ') INTO found
  FROM unnest(pg_temp.oan_section_ids()) e(section_id)
  LEFT JOIN "public"."g2p_register_sections" s ON s.section_id = e.section_id
  WHERE s.section_id IS NULL
     OR s.section_mnemonic IS DISTINCT FROM s.section_id
     OR s.section_ui_schema->>'section-id' IS DISTINCT FROM s.section_id;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'OAN sections missing, or with a mnemonic or UI section-id other than their id: %', found;
  END IF;

  SELECT string_agg(tab_section_id, ', ') INTO found FROM (
    SELECT tab_section_id FROM "public"."g2p_register_ui_tab_sections"
    WHERE section_id = ANY (pg_temp.oan_section_ids())
      AND tab_section_id IS DISTINCT FROM tab_id || '__' || section_id
    UNION ALL
    SELECT tab_section_id FROM "public"."g2p_intake_form_ui_tab_sections"
    WHERE section_id = ANY (pg_temp.oan_section_ids())
      AND tab_section_id IS DISTINCT FROM
          CASE tab_id WHEN 'a1a4d25a-1cd4-4356-abac-72482721' THEN 'farmer_intake__'
                      WHEN 'b447ab26-cef8-4fee-b7d6-b9165c066da3' THEN 'farmer_migration_intake__'
                      WHEN '9055ab43-c85d-4833-bd00-ca657bb72651' THEN 'household_intake__' END || section_id) o;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'OAN attachments not named <tab>__<section>: %', found;
  END IF;

  -- Ingestion and outgestion rows: readable ids, and the ODK data model is
  -- named after its flow; nothing is left under its earlier name or id.
  IF NOT EXISTS (SELECT 1 FROM "public"."data_models"
                 WHERE data_model_id = 'odk_to_farmer_intake' AND data_model_mnemonic = 'ODK_TO_FARMER_INTAKE')
     OR EXISTS (SELECT 1 FROM "public"."data_models" WHERE data_model_mnemonic = 'FARMER_ODK_MODEL')
     OR EXISTS (SELECT 1 FROM "public"."incoming_raw_data" WHERE data_model_id = 'FARMER_ODK_MODEL')
     OR EXISTS (SELECT 1 FROM "public"."incoming_classified_data" WHERE data_model_id = 'FARMER_ODK_MODEL')
     OR NOT EXISTS (SELECT 1 FROM "public"."incoming_model_key_paths"
                    WHERE key_path_id = 'odk_to_farmer_intake_key_path' AND data_model_id = 'odk_to_farmer_intake')
     OR NOT EXISTS (SELECT 1 FROM "public"."incoming_model_semantic_patterns"
                    WHERE semantic_pattern_id = 'odk_to_farmer_intake_pattern' AND data_model_id = 'odk_to_farmer_intake'
                      AND raw_payload_enricher_class = 'OdkToFarmerIntakeEnricher')
     OR NOT EXISTS (SELECT 1 FROM "public"."incoming_templates" t
                    JOIN "public"."g2p_registry_documents" d ON d.document_id = t.template_document_id
                    WHERE t.template_id = 'odk_to_farmer_intake_template' AND t.data_model_id = 'odk_to_farmer_intake'
                      AND d.document_store_id = 'odk_to_farmer_intake.j2') THEN
    RAISE EXCEPTION 'ODK ingestion rows odk_to_farmer_intake* are missing or inconsistent (ODK_TO_FARMER_INTAKE, meta_data/data-models/)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM "public"."outgoing_templates" t
                 JOIN "public"."g2p_registry_documents" d ON d.document_id = t.template_document_id
                 WHERE t.template_id = 'OUT-TMPL-1' AND d.document_id = 'farmer_dci_search_response_document'
                   AND d.document_store_id = 'farmer_dci_search_response.j2')
     OR NOT EXISTS (SELECT 1 FROM "public"."outgoing_templates" t
                    JOIN "public"."g2p_registry_documents" d ON d.document_id = t.template_document_id
                    WHERE t.template_id = 'farmer_registry_farmer_profile_changed_v1_template'
                      AND t.data_model_id = 'dfa42fcf-d9f2-5d75-9c11-41ace99c105e'
                      AND d.document_store_id = 'farmer_registry_farmer_profile_changed_v1.j2')
     OR NOT EXISTS (SELECT 1 FROM "public"."outgoing_topics"
                    WHERE topic_id = 'farmer_registry_farmer_profile_changed_v1_topic'
                      AND data_model_id = 'dfa42fcf-d9f2-5d75-9c11-41ace99c105e'
                      AND websub_topic = 'farmer-registry.farmer-profile.changed.v1') THEN
    RAISE EXCEPTION 'Outgestion rows (OUT-TMPL-1, farmer_registry_farmer_profile_changed_v1_*) are missing or inconsistent (meta_data/registry-outbound-messages-templates/)';
  END IF;
END $$;

-- The required Yes/No questions are selects so false has an unambiguous
-- option. Consent keeps its required flag and original agreement wording.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT required.widget_id, ', ') INTO found
  FROM (VALUES
    ('consent_form'), ('has_national_id'), ('is_household_head'), ('is_psnp_user'),
    ('knows_exact_birth_date'), ('other_land_owner'), ('other_farmer_in_household')
  ) AS required(widget_id)
  WHERE NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" != null)') w
    WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
      AND w->>'widget-id' = required.widget_id);
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Farmer Yes/No dropdown definitions are missing: %', found;
  END IF;

  SELECT string_agg(expected.widget_id || ': ' || actual.occurrences || '/' || expected.occurrences, ', ')
  INTO found
  FROM (VALUES
    ('consent_form', 1), ('has_national_id', 1), ('is_household_head', 1), ('is_psnp_user', 1),
    ('knows_exact_birth_date', 1), ('has_personal_phone', 1), ('other_land_owner', 1),
    ('other_farmer_in_household', 1)
  ) AS expected(widget_id, occurrences)
  CROSS JOIN LATERAL (
    SELECT count(DISTINCT s.section_id) AS occurrences
    FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" != null)') w
    WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
      AND w->>'widget-id' = expected.widget_id
  ) AS actual
  WHERE actual.occurrences <> expected.occurrences;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Farmer Yes/No dropdown copies changed unexpectedly: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" != null)') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND w->>'widget-id' IN (
    'consent_form', 'has_national_id', 'is_household_head', 'is_psnp_user',
    'knows_exact_birth_date', 'other_land_owner', 'other_farmer_in_household')
    AND (w->>'widget' <> 'select'
      OR w ? 'widget-data-format' AND (
        w->'widget-data-format' ? 'layout' OR w->'widget-data-format' ? 'booleanControlType'));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Farmer Yes/No questions are not configured as selects: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" != null)') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND w->>'widget-id' IN (
    'consent_form', 'has_national_id', 'is_household_head', 'is_psnp_user',
    'knows_exact_birth_date', 'other_land_owner', 'other_farmer_in_household')
    AND NOT CASE WHEN w->>'widget-id' = 'consent_form' THEN
      w#>'{widget-data-source,options}' = '[{"label":"consent_agree","value":true}]'::jsonb
    ELSE
      w#>'{widget-data-source,options}' = '[{"label":"YES","value":true},{"label":"NO","value":false}]'::jsonb
    END;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Farmer Yes/No dropdown options differ from the required boolean options: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" != null)') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND w->>'widget-id' IN (
    'has_national_id', 'is_household_head', 'is_psnp_user', 'other_land_owner',
    'knows_exact_birth_date', 'other_farmer_in_household')
    AND (w->>'widget-required' IS DISTINCT FROM 'false' OR NOT (w->'widget-data-options'->'actions' @>
      jsonb_build_array(jsonb_build_object('action', 'require', 'condition', jsonb_build_object(
        'field', w->>'widget-data-path', 'operator', 'notEquals', 'value', '__required__')))));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Required Farmer Yes/No dropdowns lost their required rule: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "consent_form")') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND (w->>'widget-required' IS DISTINCT FROM 'true'
     OR COALESCE(w->'widget-data-options'->'actions' @> '[{"action":"require"}]'::jsonb, false));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Farmer consent must keep its required flag and no additional require rule: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@.widget == "radio")') w
  WHERE s.section_id IN (SELECT section_id FROM public.g2p_register_ui_tab_sections)
    AND s.section_ui_schema->>'section-editable' = 'true' AND NOT s.is_list;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Editable record sections still contain radio widgets: %', found;
  END IF;

  SELECT string_agg(language_code, ', ') INTO found
  FROM public.registry_languages
  WHERE (core_translation::jsonb->>'true') IS DISTINCT FROM (domain_translation::jsonb->>'YES')
     OR (core_translation::jsonb->>'false') IS DISTINCT FROM (domain_translation::jsonb->>'NO')
     OR domain_translation::jsonb->>'YES' IS NULL
     OR domain_translation::jsonb->>'NO' IS NULL
     OR core_translation::jsonb->>'common.select' IS NULL;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Languages need matching true/YES, false/NO, and empty-select labels: %', found;
  END IF;

  -- Keep this at 50 characters or fewer: the single-line question label must not squeeze the dropdown.
  IF NOT EXISTS (
    SELECT 1 FROM public.registry_languages
    WHERE language_code = 'en'
      AND domain_translation::jsonb->>'relationship_with_household_head' = 'Relationship to the head (needed with a household)'
      AND char_length(domain_translation::jsonb->>'relationship_with_household_head') <= 50
  ) THEN
    RAISE EXCEPTION 'The English household relationship label must be the short single-line wording';
  END IF;
END $$;

-- No section may appear twice on a tab, on the record or on a form, and the
-- intake forms are the farmer's and the household's only. These are generic:
-- they catch any leftover row, not a fixed list of ids.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(tab_id || ':' || section_id || ' x' || n, ', ') INTO found
  FROM (SELECT tab_id, section_id, count(*) AS n
        FROM "public"."g2p_intake_form_ui_tab_sections" GROUP BY tab_id, section_id HAVING count(*) > 1) d;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Sections attached more than once to an intake tab: %', found;
  END IF;

  SELECT string_agg(tab_id || ':' || section_id || ' x' || n, ', ') INTO found
  FROM (SELECT tab_id, section_id, count(*) AS n
        FROM "public"."g2p_register_ui_tab_sections" GROUP BY tab_id, section_id HAVING count(*) > 1) d;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Sections attached more than once to a register tab: %', found;
  END IF;

  SELECT string_agg(form_id, ', ') INTO found
  FROM "public"."g2p_intake_form_definitions"
  WHERE form_id NOT IN ('a1a4d25a-1cd4-4356-abac-8782382649', '2435238a-43be-4547-87a1-711206444afd',
                        '9055ab43-c85d-4833-bd00-ca657bb72650');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Unexpected intake forms: %', found;
  END IF;

  SELECT string_agg(tab_id, ', ') INTO found
  FROM "public"."g2p_intake_form_ui_tabs"
  WHERE tab_id NOT IN ('a1a4d25a-1cd4-4356-abac-72482721', 'b447ab26-cef8-4fee-b7d6-b9165c066da3',
                       '9055ab43-c85d-4833-bd00-ca657bb72651');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Unexpected intake tabs: %', found;
  END IF;

  -- The farmer intake form asks each thing once: the OAN sections, and the
  -- upstream ones OAN does not replace. An upstream row next to its OAN copy
  -- means register-metadata/g2p_register_ui_tab_sections.sql's detach did not run.
  SELECT string_agg(tab_section_id || '->' || section_id, ', ') INTO found
  FROM "public"."g2p_intake_form_ui_tab_sections"
  WHERE tab_id = 'a1a4d25a-1cd4-4356-abac-72482721'
    AND section_id <> ALL (pg_temp.oan_section_ids())
    AND section_id <> 'household_household_household_member_section_02';
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Rows on the farmer intake tab that no current seed writes: %', found;
  END IF;
END $$;

DO $$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(f, ', ') INTO missing
  FROM (VALUES
    ('farmer_personal_details', 'first_name'),
    ('farmer_personal_details', 'first_name_local'),
    ('farmer_personal_details', 'last_name_local'),
    ('farmer_personal_details', 'mother_tongue'),
    ('farmer_personal_details', 'local_language'),
    ('farmer_personal_details', 'birth_date'),
    ('farmer_socio_economic_health', 'marital_status'),
    ('farmer_socio_economic_health', 'education_level'),
    ('farmer_identity', 'farmer-photo'),
    ('farmer_household_lookup', 'is_psnp_user'),
    ('farmer_consent', 'consent_form'),
    ('farmer_membership', 'primary_commodity'),
    ('farmer_lands', 'land_id'),
    ('farmer_lands', 'remark'),
    ('farmer_livestock', 'collected_date_ec'),
    ('farmer_farm_inputs', 'amount_improved_seed_utilized'),
    ('farmer_farm_inputs_intake', 'amount_improved_seed_utilized'),
    ('farmer_socio_economic_health', 'source_of_income_other'),
    ('farmer_household_lookup', 'is_household_head'),
    ('household_information', 'father_included'),
    ('farmer_gps_location', 'farmer_geo_point'),
    ('farmer_location', 'farmer_geo_hierarchy'),
    ('farmer_gps_location', 'enumerator-position'),
    ('farmer_lands', 'certificate_storage_id'),
    ('farmer_crops', 'is_diseased'),
    ('farmer_crops_intake', 'disease_type'),
    ('farmer_livestock_intake', 'collected_date'),
    ('farmer_farm_inputs_intake', 'machinery_types'),
    ('farmer_socio_economic_health', 'income_sources'),
    ('farmer_crops_intake', 'water_sources'),
    ('farmer_livestock_intake', 'water_sources'),
    ('farmer_farm_inputs_intake', 'finance_access_types'),
    ('farmer_identity', 'has_national_id'),
    ('farmer_socio_economic_health', 'farming_type'),
    ('household_other_farmers', 'other_farmer_in_household'),
    ('farmer_household_lookup', 'is_household_head'),
    ('household_information', 'number_of_male_members'),
    ('household_information', 'number_of_female_members'),
    ('farmer_documents', 'identity_document_1'),
    ('farmer_documents', 'identity_document_type'),
    ('farmer_phones', 'phone_number'),
    ('farmer_email', 'email'),
    ('farmer_identity', 'foundational_id'),
    ('farmer_identity', 'rid'),
    ('farmer_ids', 'ids_psut'),
    ('farmer_import_information', 'pula_id'),
    ('farmer_import_information', 'import_source'),
    ('farmer_land_summary', 'total_land_area'),
    ('farmer_enumerator', 'enumerator_name')
  ) e(section_id, field)
  CROSS JOIN LATERAL (SELECT e.section_id || '.' || e.field AS f) n
  WHERE NOT EXISTS (
    SELECT 1 FROM "public"."g2p_register_sections" s
    WHERE s.section_id = e.section_id
      AND jsonb_path_exists(s.section_ui_schema,
            'lax $.** ? (@."widget-id" == $f || @."column-key" == $f)',
            jsonb_build_object('f', e.field)));
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'OAN metadata layer incomplete, missing: %', missing;
  END IF;

  -- A form-layout widget naming an upstream widget-id that upstream no longer
  -- has comes out without a "widget" type (register-metadata/g2p_register_sections.sql).
  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO missing
  FROM "public"."g2p_register_sections" s,
       jsonb_path_query(s.section_ui_schema, 'lax $.**.widgets[*]') w
  WHERE s.section_id = ANY (pg_temp.oan_section_ids()) AND NOT w ? 'widget';
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'OAN form layout names upstream widgets that do not exist: %', missing;
  END IF;

  -- Farmer record page sections, including those partner change-request routing requires.
  SELECT string_agg(section_id, ', ') INTO missing
   FROM (VALUES ('farmer_identity'), ('farmer_personal_details'),
                ('farmer_socio_economic_health'),
               ('farmer_membership'), ('farmer_lands'), ('farmer_livestock'),
               ('farmer_farm_inputs'), ('farmer_household_lookup'), ('household_information'),
               ('farmer_location'), ('farmer_crops'), ('farmer_phones'),
               ('farmer_land_summary'), ('farmer_enumerator')) e(section_id)
  WHERE NOT EXISTS (SELECT 1 FROM "public"."g2p_register_ui_tab_sections" t WHERE t.section_id = e.section_id);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'OAN sections not on any register tab: %', missing;
  END IF;
  SELECT string_agg(section_id, ', ') INTO missing
   FROM (VALUES ('farmer_identity'), ('farmer_personal_details'),
                ('farmer_socio_economic_health'),
               ('farmer_membership'), ('farmer_lands'), ('farmer_livestock_intake'),
               ('farmer_farm_inputs_intake'), ('farmer_consent'),
               ('household_information'), ('farmer_location'), ('farmer_crops_intake'),
               ('farmer_phones'),
               ('farmer_data_migration')) e(section_id)
  WHERE NOT EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections" t WHERE t.section_id = e.section_id);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'OAN sections not on the intake form: %', missing;
  END IF;


  -- Every section partners may update must remain attached to a register tab.
  -- Pula looks the tab up by the original section id, and the enrichers require these sections.
  SELECT string_agg(e.section_id, ', ') INTO missing
  FROM (VALUES
    ('farmer_identity'), ('farmer_personal_details'), ('farmer_socio_economic_health'), ('farmer_location'),
    ('farmer_phones'), ('farmer_lands'), ('farmer_membership')
  ) e(section_id)
  WHERE NOT EXISTS (SELECT 1 FROM "public"."g2p_register_ui_tab_sections" t WHERE t.section_id = e.section_id);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Partner-updatable sections are not on a register tab: %', missing;
  END IF;

  -- Fayda route() reads this field from the attached original section; its section id is in 61_partner_auto_approve.sql.
  IF NOT EXISTS (
    SELECT 1
    FROM "public"."g2p_register_ui_tab_sections" t
    JOIN "public"."g2p_register_sections" s ON s.register_id = t.register_id AND s.section_id = t.section_id
    CROSS JOIN LATERAL jsonb_path_query(s.section_ui_schema, 'lax $.**.widgets[*]') w
    WHERE t.tab_id = 'farmer_farmer_tab' AND s.section_id = 'farmer_personal_details'
      AND w->>'widget-id' = 'first_name'
  ) THEN
    RAISE EXCEPTION 'Fayda name changes do not route to the approved farmer_personal_details section';
  END IF;
  -- Typed language and income answers have one owner; location names have one owner per unit scenario.
  SELECT string_agg(e.widget_id || ':' || COALESCE(c.owner_count, 0)::text || '/' || COALESCE(c.record_count, 0)::text, ', ') INTO missing
  FROM (VALUES
    ('other_language', 'farmer_personal_details', NULL),
    ('other_local_language', 'farmer_personal_details', NULL),
    ('source_of_income_other', 'farmer_socio_economic_health', NULL),
    ('other_woreda', 'farmer_location', 'farmer_additional_fields'),
    ('other_kebele', 'farmer_location', 'farmer_additional_fields')
  ) e(widget_id, owner_section_id, fallback_section_id)
  LEFT JOIN LATERAL (
    SELECT count(DISTINCT s.section_id) FILTER (WHERE s.section_id = e.owner_section_id) AS owner_count,
           count(DISTINCT s.section_id) FILTER (WHERE s.section_id = e.fallback_section_id) AS fallback_count,
           count(DISTINCT s.section_id) AS record_count
    FROM "public"."g2p_register_ui_tab_sections" t
    JOIN "public"."g2p_register_sections" s ON s.register_id = t.register_id AND s.section_id = t.section_id
    CROSS JOIN LATERAL jsonb_path_query(s.section_ui_schema, 'lax $.**.widgets[*]') w
    WHERE t.tab_id = 'farmer_farmer_tab' AND w->>'widget-id' = e.widget_id
  ) c ON true
  WHERE c.owner_count IS DISTINCT FROM 1
     OR c.record_count IS DISTINCT FROM CASE WHEN e.widget_id IN ('other_woreda', 'other_kebele') THEN 2 ELSE 1 END
     OR (e.widget_id IN ('other_woreda', 'other_kebele') AND c.fallback_count IS DISTINCT FROM 1)
     OR (e.widget_id NOT IN ('other_woreda', 'other_kebele') AND COALESCE(c.fallback_count, 0) <> 0);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Typed "Other" fields must appear once in their original farmer record section: %', missing;
  END IF;

  -- Every entered date, including child/table fields, uses the
  -- Gregorian calendar of the native date widget.
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'widget-id', w->>'column-key'), ', ')
    INTO missing
  FROM "public"."g2p_register_sections" s,
       jsonb_path_query(s.section_ui_schema,
         'lax $.** ? (@.widget == "date" || @.widget == "oan-next-due-date" || @.widget == "oan-ethiopian-date-input")') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND COALESCE((w->>'widget-readonly')::boolean, false) = false
    AND (w #>> '{widget-data-format,calendar}' IS DISTINCT FROM 'gregory'
         OR w->>'widget' = 'oan-ethiopian-date-input'
         OR w->>'widget-variant' = 'ethiopian');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Staff-entered dates not on the Gregorian calendar: %', missing;
  END IF;

  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
             WHERE section_id = ANY (pg_temp.oan_section_ids())
               AND jsonb_path_exists(section_ui_schema, 'lax $.** ? (@.widget == "oan-ethiopian-date")')) THEN
    RAISE EXCEPTION 'Obsolete read-only Ethiopian date widget remains in OAN metadata';
  END IF;

  -- A section replaced by an OAN one must not show twice.
  SELECT string_agg(section_id, ', ') INTO missing
  FROM (SELECT section_id FROM "public"."g2p_register_ui_tab_sections"
        UNION ALL SELECT section_id FROM "public"."g2p_intake_form_ui_tab_sections") t
  WHERE section_id IN ('farmer_household_lookup_section_01', 'farmer_farmer_location_section_03',
                       'farmer_crop_crop_details_section_01', 'farmer_crop_crop_details_intake_section_01',
                       'household_household_household_information_section_01',
                       'bc882922-9008-4902-8f4f-98db0fa8f9ad');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Upstream sections still attached next to their OAN replacement: %', missing;
  END IF;

  -- The household is asked on the farmer's intake form (register-metadata/g2p_register_ui_tab_sections.sql).
  SELECT string_agg(section_id, ', ') INTO missing
  FROM (VALUES ('household_information'), ('household_household_household_member_section_02'),
               ('household_other_farmers')) e(section_id)
  WHERE NOT EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections" t
                    WHERE t.section_id = e.section_id AND t.tab_id = 'a1a4d25a-1cd4-4356-abac-72482721');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Household sections not on the farmer intake form: %', missing;
  END IF;

  -- A new household can be entered, so the household lookup is optional (register-metadata/g2p_register_sections.sql).
  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections" s,
                   jsonb_array_elements(s."section_ui_schema" #> '{panels,0,panels,0,widgets}') w
              WHERE s."section_id" = 'farmer_household_lookup'
                AND w ->> 'widget-id' = 'household_lookup' AND (w ->> 'widget-required')::boolean IS TRUE) THEN
    RAISE EXCEPTION 'The household lookup on the farmer form is still required';
  END IF;

  SELECT string_agg(tab_id || ':' || section_id, ', ') INTO missing
  FROM (VALUES
    ('farmer_farmer_tab', 'farmer_identity'),
    ('farmer_farmer_tab', 'farmer_personal_details')
  ) e(tab_id, section_id)
  WHERE NOT EXISTS (
    SELECT 1 FROM "public"."g2p_register_ui_tab_sections" t
    WHERE t."tab_id" = e.tab_id AND t."section_id" = e.section_id
  );
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Personal Information sections are not placed on the Farmer register tab: %', missing;
  END IF;

  SELECT string_agg(tab_id || ':' || section_id, ', ') INTO missing
  FROM (VALUES
    ('a1a4d25a-1cd4-4356-abac-72482721', 'farmer_identity'),
    ('a1a4d25a-1cd4-4356-abac-72482721', 'farmer_personal_details')
  ) e(tab_id, section_id)
  WHERE NOT EXISTS (
    SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections" t
    WHERE t."tab_id" = e.tab_id AND t."section_id" = e.section_id
  );
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Personal Information sections are not placed on the Farmer intake tab: %', missing;
  END IF;

  SELECT string_agg(section_mnemonic, ', ') INTO missing
  FROM "public"."g2p_register_sections"
  WHERE section_id IN ('farmer_identity', 'farmer_personal_details')
  GROUP BY section_mnemonic
  HAVING count(*) > 1;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Personal Information section mnemonics are not unique: %', missing;
  END IF;

  -- The Fayda ID is typed by staff (approval is the control); verification is
  -- the platform's id-authentication widget on the farmer's record only.
  IF (
    SELECT count(*) <> 1 OR bool_or(w->>'widget' IS DISTINCT FROM 'oan-fayda-id' OR (w->>'widget-readonly')::boolean IS TRUE)
    FROM g2p_register_sections, jsonb_path_query(section_ui_schema, 'strict $.**') w
    WHERE section_id = 'farmer_identity'
      AND jsonb_typeof(w) = 'object' AND w ? 'widget' AND w->>'widget-id' = 'foundational_id'
  ) THEN
    RAISE EXCEPTION 'The Fayda ID on the Identity section must be one editable oan-fayda-id widget (the text input that trims the ID)';
  END IF;
  IF EXISTS (SELECT 1 FROM g2p_register_sections
             WHERE section_id IN (SELECT pg_temp.oan_used_sections())
               AND jsonb_path_exists(section_ui_schema, 'lax $.** ? (@.widget == "oan-identity-verification")')) THEN
    RAISE EXCEPTION 'The retired OAN verification popup widget is still configured';
  END IF;
  IF EXISTS (
    SELECT 1 FROM "public"."g2p_register_ui_tab_sections" t
    JOIN "public"."g2p_register_sections" s ON s.section_id = t.section_id
    WHERE t.register_id = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd'
      AND jsonb_path_exists(s.section_ui_schema, 'lax $.** ? (@.widget == "id-authentication")')
  ) THEN
    RAISE EXCEPTION 'The Fayda ID verification card (id-authentication) is off the farmer record';
  END IF;
  -- Every dropdown's options come from Master Data (widget-data-source type
  -- "api", service "attributes"); a yes/no is a boolean, not a list. The one
  -- exception is the display of a code the server derives (the land
  -- summary's ownership: owner, tenant or hybrid), which nobody chooses. A
  -- value an integration sets, such as the Fayda ID status, is read-only text.
  IF EXISTS (
    SELECT 1 FROM "public"."g2p_register_sections", jsonb_path_query(section_ui_schema, 'strict $.**') w
    WHERE section_id = ANY (pg_temp.oan_section_ids())
      AND jsonb_typeof(w) = 'object' AND w->>'widget' IN ('select', 'multi-select')
      AND NOT (section_id = 'farmer_land_summary' AND w->>'widget-id' = 'land_ownership')
      AND w->'widget-data-source'->>'type' = 'static'
      AND EXISTS (SELECT 1 FROM jsonb_array_elements(w->'widget-data-source'->'options') o
                  WHERE jsonb_typeof(o->'value') <> 'boolean')
  ) THEN
    RAISE EXCEPTION 'A choice list is written in the registry metadata; every dropdown comes from Master Data';
  END IF;
  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
             WHERE section_id = 'farmer_identity_verification'
               AND section_ui_schema::text LIKE '%"foundationalId"%') THEN
    RAISE EXCEPTION 'The Fayda ID is shown in Identity; the verification box must not show it a second time';
  END IF;
  IF EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections"
             WHERE section_id = 'farmer_identity_verification') THEN
    RAISE EXCEPTION 'Record verification must not be on the intake form; core authenticates register records';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections"
                 WHERE tab_id = 'a1a4d25a-1cd4-4356-abac-72482721' AND section_id = 'farmer_household_lookup') THEN
    RAISE EXCEPTION 'The household lookup with the household-head question is not on the farmer intake form';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM "public"."g2p_register_definitions"
    WHERE register_id = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd' AND requires_registrant_authentication
  ) THEN
    RAISE EXCEPTION 'Fayda Verify must be enabled; this flag is not a finalize verification gate';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM (
      SELECT
        max(section_order) FILTER (WHERE section_id = 'farmer_identity') AS identity_order,
        max(section_order) FILTER (WHERE section_id = 'farmer_personal_details') AS details_order
      FROM "public"."g2p_register_ui_tab_sections"
      WHERE tab_id = 'farmer_farmer_tab'
    ) o
    WHERE NOT (identity_order < details_order)
  ) THEN
    RAISE EXCEPTION 'Farmer register Personal Information sections are out of order';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM (
      SELECT
        max(section_order) FILTER (WHERE section_id = 'farmer_consent') AS consent_order,
        max(section_order) FILTER (WHERE section_id = 'farmer_household_lookup') AS household_order,
        max(section_order) FILTER (WHERE section_id = 'farmer_identity') AS identity_order,
        max(section_order) FILTER (WHERE section_id = 'farmer_location') AS location_order,
        max(section_order) FILTER (WHERE section_id = 'farmer_personal_details') AS details_order
      FROM "public"."g2p_intake_form_ui_tab_sections"
      WHERE tab_id = 'a1a4d25a-1cd4-4356-abac-72482721'
    ) o
    -- The ODK form's order: consent, household, national ID, location, personal information.
    WHERE NOT (consent_order < household_order AND household_order < identity_order
               AND identity_order < location_order AND location_order < details_order)
  ) THEN
    RAISE EXCEPTION 'Farmer intake sections are not in the ODK form''s order (consent, household, identity, location, personal information)';
  END IF;
END $$;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema,
        'lax $.** ? (@.widget == "select")') w
    WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
      AND w #>> '{widget-data-source,service}' = 'attributes'
      AND w #>> '{widget-data-source,valueKey}' = 'value_id'
  ) THEN
    RAISE EXCEPTION 'MDS-backed selects must store value_code for the core validator';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema,
        'lax $.** ? (@."column-key" == "year_of_acquisition" || @."widget-id" == "year_of_acquisition")') w
    WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
      AND (w #>> '{widget-data-format,dateConstraint}') IS DISTINCT FROM 'past-only'
  ) THEN
    RAISE EXCEPTION 'Year of Acquisition widgets must block future dates';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema,
        'lax $.** ? (@."column-key" == "collected_date" || @."widget-id" == "collected_date")') w
    WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
      AND (w #>> '{widget-data-format,dateConstraint}') IS DISTINCT FROM 'past-only'
  ) THEN
    RAISE EXCEPTION 'Livestock Count Date widgets must block future dates';
  END IF;
END $$;

-- Every name widget carries the name rule (register-metadata/g2p_register_sections.sql): the letters
-- pattern, the 100-character limit and its message (in plain words, register-metadata/g2p_register_sections.sql). The pattern is also run
-- here, so a pattern the database cannot read, or one that lets digits in,
-- fails the seed.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'column-key', w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema,
      'lax $.** ? (@.widget != null && (@."widget-id" == "first_name" || @."widget-id" == "middle_name" || @."widget-id" == "last_name"
        || @."widget-id" == "first_name_local" || @."widget-id" == "middle_name_local" || @."widget-id" == "last_name_local"
        || @."column-key" == "first_name" || @."column-key" == "middle_name" || @."column-key" == "last_name"
        || @."column-key" == "first_name_local" || @."column-key" == "middle_name_local" || @."column-key" == "last_name_local"))') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND ((w #>> '{widget-data-validation,pattern}') IS NULL
     OR (w #>> '{widget-data-validation,maxLength}') IS DISTINCT FROM '100'
     OR (w #>> '{widget-data-validation,patternMessage}') IS DISTINCT FROM 'Use letters only; spaces, apostrophes and hyphens are allowed.'
     OR NOT ('Abebe Kebede' ~ (w #>> '{widget-data-validation,pattern}'))
     OR NOT ('O''Neil' ~ (w #>> '{widget-data-validation,pattern}'))
     OR 'E2E Test' ~ (w #>> '{widget-data-validation,pattern}')
     OR '  ' ~ (w #>> '{widget-data-validation,pattern}'));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Name widgets must carry the name rule (register-metadata/g2p_register_sections.sql): %', found;
  END IF;
END $$;

-- The names in Amharic take Ethiopic letters only (register-metadata/g2p_register_sections.sql, G2R-625).
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'column-key', w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema,
      'lax $.** ? (@.widget != null && (@."widget-id" == "first_name_amharic" || @."widget-id" == "father_name_amharic"
        || @."widget-id" == "grandfather_name_amharic" || @."column-key" == "first_name_amharic"
        || @."column-key" == "father_name_amharic" || @."column-key" == "grandfather_name_amharic"))') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND ((w #>> '{widget-data-validation,pattern}') IS NULL
     OR (w #>> '{widget-data-validation,maxLength}') IS DISTINCT FROM '100'
     OR (w #>> '{widget-data-validation,patternMessage}') IS DISTINCT FROM 'Use Amharic (Ethiopic script) letters only, with single spaces between words.'
     OR NOT ('አበበ ከበደ' ~ (w #>> '{widget-data-validation,pattern}'))
     OR NOT (E'\u1308\u135D' ~ (w #>> '{widget-data-validation,pattern}'))
     OR 'Abebe' ~ (w #>> '{widget-data-validation,pattern}')
     OR 'አበበ  ከበደ' ~ (w #>> '{widget-data-validation,pattern}')
     -- A combining mark follows a letter; alone, or as a word by itself, it is no name.
     OR E'\u135D' ~ (w #>> '{widget-data-validation,pattern}')
     OR E'\u12A0\u1260\u1260 \u135F' ~ (w #>> '{widget-data-validation,pattern}'));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Amharic name widgets must carry the Ethiopic rule (register-metadata/g2p_register_sections.sql): %', found;
  END IF;
END $$;

-- Personal information is one section: the Name section and the second
-- language question are retired (register-metadata/g2p_register_sections.sql, 22_retired_rows.sql),
-- and no widget id is used twice inside the merged section.
DO $$
DECLARE
  found text;
BEGIN
  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections" WHERE "section_id" = 'farmer_name')
     OR EXISTS (SELECT 1 FROM "public"."g2p_register_ui_tab_sections" WHERE "section_id" = 'farmer_name')
     OR EXISTS (SELECT 1 FROM "public"."g2p_intake_form_ui_tab_sections" WHERE "section_id" = 'farmer_name') THEN
    RAISE EXCEPTION 'The Name section is retired; it is part of farmer_personal_details';
  END IF;

  SELECT string_agg(widget_id, ', ') INTO found
  FROM (
    SELECT w->>'widget-id' AS widget_id
    FROM "public"."g2p_register_sections" s,
         jsonb_path_query(s.section_ui_schema, 'strict $.**') w
    WHERE s.section_id = 'farmer_personal_details'
      AND jsonb_typeof(w) = 'object' AND w ? 'widget' AND w ? 'widget-id'
    GROUP BY w->>'widget-id' HAVING count(*) > 1
  ) d;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Personal information repeats a widget id: %', found;
  END IF;

  SELECT string_agg(DISTINCT s.section_id, ', ') INTO found
  FROM "public"."g2p_register_sections" s
  WHERE s.section_id = ANY (pg_temp.oan_section_ids())
    AND jsonb_path_exists(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "language_spoken")');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'The farmer''s language is asked as the ODK form asks it (mother tongue and local language), not as one question: %', found;
  END IF;
END $$;

-- Every label in Personal information is a key that has English text, and the
-- Fayda ID label names the FAN (the field takes the FAN; the FIN is the farmer's fin).
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT w->>'widget-label', ', ') INTO found
  FROM "public"."g2p_register_sections" s,
       jsonb_path_query(s.section_ui_schema, 'strict $.**') w,
       "public"."registry_languages" l
  WHERE s.section_id = 'farmer_personal_details'
    AND l."is_default"
    AND jsonb_typeof(w) = 'object' AND w ? 'widget-label'
    AND COALESCE(NULLIF(l."domain_translation"::jsonb ->> (w->>'widget-label'), ''),
                 NULLIF(l."core_translation"::jsonb ->> (w->>'widget-label'), '')) IS NULL;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Personal information labels with no English text: %', found;
  END IF;

  IF EXISTS (SELECT 1 FROM "public"."registry_languages" l
             WHERE l."is_default" AND l."domain_translation"::jsonb ->> 'fayda_fin' IS DISTINCT FROM 'Fayda Alias Number (FAN)') THEN
    RAISE EXCEPTION 'The Fayda ID label must read "Fayda Alias Number (FAN)"';
  END IF;
END $$;

-- Format rules of the mandatory identifiers, written in the metadata once and
-- read by the staff UI and the server alike. The patterns are run here, so one
-- the database cannot read, or one that lets a wrong value in, fails the seed.
DO $$
DECLARE
  found text;
BEGIN
  -- Fayda ID: the 16-digit FAN, digits only. A 12-digit FIN is refused: it is the farmer's fin.
  SELECT string_agg(DISTINCT s.section_id, ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "foundational_id" && @.widget != null)') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND ((w #>> '{widget-data-validation,pattern}') IS NULL
     OR NOT ('1234567890123456' ~ (w #>> '{widget-data-validation,pattern}'))
     OR '123456789012' ~ (w #>> '{widget-data-validation,pattern}')
     OR '12345678901' ~ (w #>> '{widget-data-validation,pattern}')
     OR '1234567890123' ~ (w #>> '{widget-data-validation,pattern}')
     OR '12345678901234567' ~ (w #>> '{widget-data-validation,pattern}')
     OR '12345678901A' ~ (w #>> '{widget-data-validation,pattern}'));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'The Fayda ID must take a 16-digit FAN only: %', found;
  END IF;

  -- The FIN itself: kept, never shown (its 12-digit rule is on the server,
  -- coded_values.fin_problem). Its check details are in the data migration related fields.
  SELECT string_agg(DISTINCT s.section_id, ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@.widget != null && (@."widget-id" like_regex "^fin$"
                                                          || @."column-key" like_regex "^fin$"))') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections());
  -- Only a screen can show the FIN. A retired, unattached schema row is not a screen.
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'The FIN is not shown on any screen: %', found;
  END IF;

  -- Phone number: an Ethiopian mobile number (register-metadata/g2p_register_sections.sql).
  SELECT string_agg(DISTINCT s.section_id, ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema,
      'lax $.** ? (@."column-key" == "phone_number" && @.widget == "phone")') w
  WHERE s.section_id = 'farmer_phones'
    AND ((w #>> '{widget-data-validation,pattern}') IS NULL
     OR (w #>> '{widget-data-validation,patternMessage}') IS DISTINCT FROM 'Enter a mobile number such as 0912345678 or +251912345678.'
     OR NOT ('0912345678' ~ (w #>> '{widget-data-validation,pattern}'))
     OR NOT ('+251912345678' ~ (w #>> '{widget-data-validation,pattern}'))
     OR NOT ('912345678' ~ (w #>> '{widget-data-validation,pattern}'))
     OR NOT ('0712345678' ~ (w #>> '{widget-data-validation,pattern}'))
     OR '12345' ~ (w #>> '{widget-data-validation,pattern}')
     OR 'abcdefghi' ~ (w #>> '{widget-data-validation,pattern}')
     OR '0812345678' ~ (w #>> '{widget-data-validation,pattern}')
     OR '09123456789' ~ (w #>> '{widget-data-validation,pattern}'));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'The phone number must take an Ethiopian mobile number only (register-metadata/g2p_register_sections.sql): %', found;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."column-key" == "phone_number")') w
    WHERE s.section_id = 'farmer_phones') THEN
    RAISE EXCEPTION 'The phone number column is missing from the farmer phone numbers section';
  END IF;
END $$;

-- Phone ownership is required in the web row window, but absent from the server
-- row rules so ODK, imports, Pula, copied and earlier rows remain accepted.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "phones_table")') t,
      jsonb_array_elements(t->'widget-data-columns') c
    WHERE s.section_id = 'farmer_phones' AND (t->>'widget-required')::boolean IS TRUE
      AND c->>'column-key' = 'is_own_phone'
      AND (c->>'widget-required')::boolean IS FALSE
      AND NOT (c ? 'widget-data-default')
      AND c->'widget-data-options'->'actions' @> '[{"action":"require","condition":{"field":"is_own_phone","operator":"notEquals","value":"__required__"}}]'::jsonb
  ) THEN
    RAISE EXCEPTION 'Phone ownership must be answered in the required phone row without a default';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "phone_number_needed")') w
    WHERE s.section_id = 'farmer_phones' AND w->>'widget' = 'display'
  ) OR NOT EXISTS (
    SELECT 1 FROM public.registry_languages l
    WHERE l.language_code = 'en'
      AND l.domain_translation::jsonb->>'phone_number_needed' =
          'Enter a phone number, either the farmer''s own or another person''s'
  ) THEN
    RAISE EXCEPTION 'The phone-number instruction must be visible and have English text';
  END IF;
END $$;

-- Farmer and household-member relationship lists leave out the current Master
-- Data head value and the old code; stored codes are still translated.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(expected.section_id || '.' || expected.field, ', ') INTO found
  FROM (VALUES
    ('farmer_household_lookup', 'relationship_to_head'),
    ('farmer_household_members', 'relationship_to_the_head'),
    ('household_members', 'relationship_to_the_head')
  ) expected(section_id, field)
  WHERE NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections s
    WHERE s.section_ui_schema->>'section-id' = expected.section_id
      AND (s.section_ui_schema::text LIKE ('%"widget-id": "' || expected.field || '"%')
        OR s.section_ui_schema::text LIKE ('%"column-key": "' || expected.field || '"%'))
      AND s.section_ui_schema::text ~ '"exclude_values"[[:space:]]*:[[:space:]]*\[[[:space:]]*"SELF"[[:space:]]*,[[:space:]]*"Head"[[:space:]]*\]'
  );
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Relationship lists must exclude Head and SELF: %', found;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM public.registry_languages l
      WHERE l.language_code = 'en'
        AND l.domain_translation::jsonb->>'Head' = 'Head of household'
        AND l.domain_translation::jsonb->>'SELF' = 'Head of household') THEN
    RAISE EXCEPTION 'Stored Head and SELF relationship values must keep their readable labels';
  END IF;
END $$;

-- Required fields are enforced by the server from the metadata alone
-- (register_domain/services/required_fields.py), reading each required widget
-- at "<register id>.<field>" of its own section's register. A required widget
-- of an intake form section that points anywhere else would be required in
-- the browser and never on the server, so none may.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'widget-id', w->>'column-key'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema,
      'lax $.** ? (@."widget-required" == true && @."widget-id" != null && @.widget != null)') w
  WHERE s.section_id IN (SELECT section_id FROM public.g2p_intake_form_ui_tab_sections)
    AND NOT s.is_list
    AND w->>'widget' NOT IN ('table', 'dialog-table', 'register-lookup', 'parent-lookup', 'display', 'header-section')
    AND split_part(COALESCE(w #>> '{widget-data-path,value}', w->>'widget-data-path'), '.', 1)
        IS DISTINCT FROM s.section_register_id;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Required widgets that the server cannot check (their path is not of the section''s register): %', found;
  END IF;

  -- Gen1 asks for a farmer's First Name and Father's Name (the middle name) and
  -- nothing else, so they are required in the metadata
  -- (register-metadata/g2p_register_sections.sql).
  SELECT string_agg(id, ', ') INTO found FROM (VALUES
      ('farmer_personal_details', 'first_name'), ('farmer_personal_details', 'middle_name')
    ) r(section_id, widget_id) JOIN LATERAL (SELECT r.section_id || '.' || r.widget_id AS id) i ON true
  WHERE NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections s,
      jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-required" == true)') w
    WHERE s.section_id = r.section_id AND w->>'widget-id' = r.widget_id);
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Fields every farmer must have are not required in the section metadata: %', found;
  END IF;

  -- Nothing else is required: a field is mandatory where the ODK form (farmer_profile 2.4.4)
  -- makes it so and the web can say it the same way, always or by a "require" rule on an answer of
  -- the same section or row; plus Gen1's names, a crop, a livestock row's type and number, a phone
  -- row's number and type, the parent link and the land unit.
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'widget-id', w->>'column-key'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-required" == true)') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND COALESCE(w->>'widget-id', w->>'column-key') NOT IN
    ('first_name', 'middle_name', 'last_name', 'link_internal_record_id', 'land_ownership_type', 'unit',
     'commodity', 'livestock_type', 'head_count', 'phone_number', 'phone_type', 'consent_form',
     'is_household_head', 'is_psnp_user', 'has_national_id',
     'knows_exact_birth_date', 'farmer_geo_hierarchy', 'mother_tongue', 'gender',
     'farming_type', 'marital_status', 'education_level', 'income_sources', 'land_kebele',
     'access_to_finance', 'has_personal_phone',
     -- "Another farmer in the household?" is always shown and answered Yes or No by every farmer (ODK 2.4.4 asks
     -- it of a household head only); required in the section metadata.
     'other_farmer_in_household',
     -- Another land owner in the household: answered Yes or No on Farmer registration (it starts at No); the
     -- data migration form asks it optionally (register_domain/services/migration_form.py).
     'other_land_owner',
     -- The household's size and its male and female members, which the household's server rule requires
     -- (g2p_register_domain_service_household.py).
     'size_of_group', 'number_of_male_members', 'number_of_female_members',
     -- ODK 2.4.4 requires a phone (the primary or the other number). The pinned latitude is required
     -- by a rule below (only for a farmer entered on the web). The Local Language is optional in
     -- 2.4.4, so it is not here.
     'phones_table');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Fields that the ODK form does not require are required in the section metadata: %', found;
  END IF;
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'widget-id', w->>'column-key'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (exists(@."widget-data-options".actions[*] ? (@.action == "require")))') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND COALESCE(w->>'widget-id', w->>'column-key') NOT IN
    ('foundational_id', 'rid', 'birth_date', 'estimated_age',
     'source_of_income_other', 'finance_access_types', 'land_id', 'land_size', 'relationship_to_head',
     'other_language', 'other_local_language',
     -- These seven Yes/No questions use an always-true self-sentinel condition so the dropdown can render false
     -- without the widget package's truthiness-based required border, while UI and intake still require them.
     'has_national_id', 'is_household_head', 'is_psnp_user',
     'knows_exact_birth_date', 'has_personal_phone', 'other_land_owner', 'is_own_phone',
     -- ODK 2.4.4: the Amharic names when the Local Language is Amharic, the
     -- livestock types for livestock farming (the commodities are not required: the form hides an other
     -- farmer's crop section), a land's certificate for an owner or a
     -- tenant, and "another farmer in the household" of a household head. The names in the farmer's
     -- language are optional: 2.4.4 asks them only for a language that is neither empty nor Amharic,
     -- which one condition cannot say, and a migrated farmer without a language must not be held.
     'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic',
     'livestock_types_owned', 'certificate_storage_id', 'other_farmer_in_household',
     -- the map pin of a farmer entered on the web; an ODK or imported record holds what its source asked.
     'farmer_latitude',
     -- the location and a land's kebele, required until a name the list does not have is typed beside them
     -- (ODK 2.4.4: woreda / land kebele "other" with their required other_woreda / other_land_kebele), and the
     -- woreda and kebele typed when "Other" is picked (ODK 2.4.4: "other" with its required other_woreda / other_kebele).
     'farmer_geo_hierarchy', 'land_kebele', 'other_woreda', 'other_kebele');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Fields with a "require" rule that the ODK form has no counterpart for: %', found;
  END IF;

  -- No field of the membership, documents or photo sections is required.
  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema,
      'lax $.**.widgets[*] ? (@."widget-required" == true || @."widget-data-options".actions[*].action == "require")') w
  WHERE s.section_id IN ('farmer_membership', 'farmer_documents', 'farmer_photo');
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Fields that must be optional are required in the section metadata: %', found;
  END IF;
END $$;

-- Has a personal phone is display-only in Personal information; the phone row
-- remains the only place staff answer it, and the displayed value hides while empty.
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || '.' || (w->>'widget-id'), ', ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.** ? (@."widget-id" == "has_personal_phone")') w
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND (s.section_id <> 'farmer_personal_details'
      OR w->>'widget' <> 'select'
      OR w->>'widget-label' IS DISTINCT FROM 'personal_phone_question'
      OR w->>'widget-readonly' IS DISTINCT FROM 'true'
      OR w->>'widget-required' IS DISTINCT FROM 'false'
      OR w->'widget-data-options'->'actions' IS DISTINCT FROM jsonb_build_array(
        jsonb_build_object('action', 'show', 'condition', jsonb_build_object(
          'field', w->>'widget-data-path', 'operator', 'notEmpty')),
        jsonb_build_object('action', 'disable', 'condition', jsonb_build_object(
          'field', w->>'widget-data-path', 'operator', 'notEquals', 'value', '__never__'))));
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Has a personal phone must be display-only and hidden while empty: %', found;
  END IF;
END $$;

-- Format messages are shown as stored (the widget library does not translate
-- them), so none may be a translation key (register-metadata/g2p_register_sections.sql).
DO $$
DECLARE
  found text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || ': ' || (m #>> '{}'), '; ') INTO found
  FROM public.g2p_register_sections s,
    jsonb_path_query(s.section_ui_schema, 'lax $.**.patternMessage') m
  WHERE s.section_id IN (SELECT pg_temp.oan_used_sections())
    AND (m #>> '{}') ~ '^[a-z0-9]+(_[a-z0-9]+)+$';
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'Format messages must be plain text, not keys: %', found;
  END IF;
END $$;
