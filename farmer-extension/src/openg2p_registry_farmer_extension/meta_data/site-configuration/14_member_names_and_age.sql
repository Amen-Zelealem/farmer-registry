-- The household members' names in the farmer's language and in Amharic, and
-- their estimated age, as the farmer has them (register_domain/fields.py,
-- HouseholdMember). The ODK form asks them for every member.
--
-- The two members tables (Household tab and farmer form) get the six names
-- after the English grandfather's name and the age after the birth date. The
-- dialog lays its fields out two to a row, so the names alternate: the
-- farmer's language on the left, Amharic on the right (the four columns before
-- them fill two rows). They
-- are asked in the add and edit dialog only ("column-visible-in-table": false),
-- so the table keeps its columns. Labels are the farmer's own, the English
-- names' too: upstream's middle name is the father's name, so all nine names
-- read First, Father's and Grandfather's name with their language.
--
-- Runs before 19_name_rules.sql, which gives the names the letters-only rule
-- by column key. A member's birth date is no longer required on its own: the
-- birth date or the estimated age is. Idempotent: the columns are placed the same way on every run.
CREATE OR REPLACE FUNCTION pg_temp.oan_member_names_and_age(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
  col jsonb;
  cols jsonb;
  names constant jsonb := (
    SELECT jsonb_agg(jsonb_build_object(
             'widget', 'text', 'column-key', n.key, 'widget-type', 'input', 'widget-label', n.label,
             'widget-readonly', false, 'widget-required', false, 'widget-data-path', n.key,
             'widget-data-validation', jsonb_build_object('maxLength', 100),
             'column-visible-in-table', false) ORDER BY n.ord)
    FROM (VALUES (1, 'first_name_local', 'first_name_local'),
                 (2, 'first_name_amharic', 'first_name_amharic'),
                 (3, 'middle_name_local', 'fathers_name_local'),
                 (4, 'father_name_amharic', 'father_name_amharic'),
                 (5, 'last_name_local', 'grandfathers_name_local'),
                 (6, 'grandfather_name_amharic', 'grandfather_name_amharic')) n(ord, key, label));
  age constant jsonb := '{"widget": "number", "column-key": "estimated_age", "widget-type": "input",
    "widget-label": "estimated_age", "widget-readonly": false, "widget-required": false,
    "widget-data-path": "estimated_age", "widget-data-format": {"numericType": "integer", "allowSigned": false},
    "widget-data-validation": {"min": 0, "max": 120}, "widget-data-helptext": "member_birth_date_or_age",
    "column-visible-in-table": false}';
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.oan_member_names_and_age(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_member_names_and_age(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF jsonb_typeof(node->'widget-data-columns') = 'array'
       AND jsonb_path_exists(node->'widget-data-columns', '$[*] ? (@."column-key" == "relationship_to_the_head")') THEN
      -- Placed afresh on every run, so a table that has them in an earlier
      -- order gets this one.
      cols := '[]'::jsonb;
      FOR col IN SELECT value FROM jsonb_array_elements(result->'widget-data-columns')
                 WHERE NOT value->>'column-key' = ANY (ARRAY['first_name_local', 'middle_name_local', 'last_name_local',
                   'first_name_amharic', 'father_name_amharic', 'grandfather_name_amharic', 'estimated_age']) LOOP
        cols := cols || jsonb_build_array(col);
        IF col->>'column-key' = 'last_name' THEN
          cols := cols || names;
        ELSIF col->>'column-key' = 'birth_date' THEN
          cols := cols || jsonb_build_array(age);
        END IF;
      END LOOP;
      -- The birth date or the age: neither is required alone; the server
      -- refuses a member with neither (derivations.birth_date_or_age_problems).
      cols := (SELECT jsonb_agg(CASE WHEN c->>'column-key' = 'birth_date'
                                     THEN c || '{"widget-required": false, "widget-data-helptext": "member_birth_date_or_age"}'
                                     ELSE c END ORDER BY ord)
               FROM jsonb_array_elements(cols) WITH ORDINALITY x(c, ord));
      result := jsonb_set(result, '{widget-data-columns}', cols);
    END IF;
    -- The English names, labelled as the farmer's (re-applied on every run).
    IF jsonb_typeof(result->'widget-data-columns') = 'array'
       AND jsonb_path_exists(result->'widget-data-columns', '$[*] ? (@."column-key" == "relationship_to_the_head")') THEN
      SELECT jsonb_agg(CASE c->>'column-key'
                         WHEN 'first_name' THEN c || '{"widget-label": "first_name_eng"}'
                         WHEN 'middle_name' THEN c || '{"widget-label": "fathers_name_eng"}'
                         WHEN 'last_name' THEN c || '{"widget-label": "grandfathers_name_eng"}'
                         ELSE c END ORDER BY ord)
        INTO cols FROM jsonb_array_elements(result->'widget-data-columns') WITH ORDINALITY x(c, ord);
      result := jsonb_set(result, '{widget-data-columns}', cols);
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE public.g2p_register_sections
SET section_ui_schema = pg_temp.oan_member_names_and_age(section_ui_schema::jsonb)
WHERE section_id IN ('farmer_household_household_member_section_02', 'household_household_household_member_section_02');

DO $check$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(s.section_id || '.' || f.key, ', ') INTO missing
  FROM (VALUES ('farmer_household_household_member_section_02'), ('household_household_household_member_section_02')) s(section_id)
  CROSS JOIN (VALUES ('first_name_local'), ('middle_name_local'), ('last_name_local'), ('first_name_amharic'),
                     ('father_name_amharic'), ('grandfather_name_amharic'), ('estimated_age')) f(key)
  WHERE NOT EXISTS (
    SELECT 1 FROM public.g2p_register_sections r
    WHERE r.section_id = s.section_id
      AND jsonb_path_exists(r.section_ui_schema::jsonb, 'lax $.** ? (@."column-key" == $k)', jsonb_build_object('k', f.key)));
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Household members tables lack: %', missing;
  END IF;
END $check$;
