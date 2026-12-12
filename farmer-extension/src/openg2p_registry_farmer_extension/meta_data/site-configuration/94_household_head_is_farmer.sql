-- The household head on the farmer form, as on the ODK form.
--
-- ODK asks whether the farmer is the household head and, on Yes, lists only
-- the other members: the farmer is the head row and the household size counts
-- the farmer (odk/transform.py). Its relationship choices are Master Data's
-- RELATIONSHIP_TO_HEAD without SELF (odk/tools/build_mds_form.py): the head is
-- never another member's answer.
--
-- The farmer form does the same. The staff UI keeps the farmer's row in the
-- members table as the head (ui/staff-ui/overrides/src/oan/intake/householdHead.ts),
-- and the relationship column of both members tables leaves SELF out of its
-- options: "exclude_values" in its data source params, which the staff UI's
-- data source handler applies (src/oan/widgets/excludedValues.ts). The code
-- list itself stays in Master Data, and the server still refuses SELF for a
-- member who is not the head. Idempotent.
CREATE OR REPLACE FUNCTION pg_temp.oan_relationship_without_self(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.oan_relationship_without_self(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_relationship_without_self(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF node->>'column-key' = 'relationship_to_the_head'
       AND node #>> '{widget-data-source,params,attribute_id}' = 'RELATIONSHIP_TO_HEAD' THEN
      result := jsonb_set(result, '{widget-data-source,params,exclude_values}', '["SELF"]'::jsonb);
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE public.g2p_register_sections
SET section_ui_schema = pg_temp.oan_relationship_without_self(section_ui_schema::jsonb)
WHERE section_id IN ('farmer_household_household_member_section_02', 'household_household_household_member_section_02');

-- The members table's help texts say who the head is.
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "size_of_group_helptext": "Everyone in the household, the head included: at least male + female members. Not every member has to be listed below.",
 "is_head_helptext": "Exactly one member is the head. When the farmer is the household head, the farmer is listed and marked as the head automatically.",
 "relationship_to_the_head_helptext": "Required for every member who is not the head."
}'::jsonb)::json
WHERE "language_code" = 'en';

DO $check$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(s.section_id, ', ') INTO missing
  FROM (VALUES ('farmer_household_household_member_section_02'), ('household_household_household_member_section_02')) s(section_id)
  WHERE NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections r
    WHERE r.section_id = s.section_id
      AND jsonb_path_exists(r.section_ui_schema::jsonb,
            'lax $.** ? (@."column-key" == "relationship_to_the_head" && @."widget-data-source".params.exclude_values[*] == "SELF")'));
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Household members tables still offer SELF as a relationship to the head (94_household_head_is_farmer.sql): %', missing;
  END IF;
END $check$;
