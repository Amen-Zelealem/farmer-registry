-- Required fields as in Gen1 (OAN_Registries), and nothing more.
--
-- Gen1 saves an individual with only First Name (English) and Father's Name
-- (English). Its child records ask for a little more, and only inside the row:
--   land        ownership type, total land area
--   crop        crop
--   livestock   livestock type, number of livestock
--   phone       phone number, phone type
-- Everything else on the form is optional in Gen1, so it is optional here.
--
-- Gen1's Father's Name is the registry's middle name; the grandfather's name
-- (last name) is optional. A household member is a Gen1 individual too, so a
-- member row needs the same two names.
--
-- Two fields stay required for structure, not because Gen1 asks for them:
-- link_internal_record_id (the parent a crop, livestock or farm input row
-- hangs from, filled in by the form) and the land unit (the area has no
-- meaning without it; the form defaults it).
--
-- Every required flag and every "require" rule of the register sections is
-- cleared, then the Gen1 set above is switched on. Idempotent; it runs after
-- the files that wrote those flags.
CREATE OR REPLACE FUNCTION pg_temp.oan_gen1_required(node jsonb, sid text, names boolean)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
  wid text;
  kept text[] := ARRAY['link_internal_record_id', 'first_name', 'middle_name',
                       'land_ownership_type', 'land_size', 'unit',
                       'commodity', 'livestock_type'];
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.oan_gen1_required(value, sid, names) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    -- A "require" rule (an element of an actions array) is dropped.
    IF node->>'action' = 'require' THEN
      RETURN NULL;
    END IF;
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_gen1_required(value, sid, names)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF jsonb_typeof(result->'actions') = 'array' THEN
      result := jsonb_set(result, '{actions}',
        COALESCE((SELECT jsonb_agg(a) FROM jsonb_array_elements(result->'actions') a
                  WHERE jsonb_typeof(a) = 'object' AND a->>'action' IS DISTINCT FROM 'require'), '[]'::jsonb));
    END IF;
    wid := COALESCE(node->>'widget-id', node->>'column-key');
    IF wid IS NOT NULL AND (node ? 'widget' OR node ? 'column-key') THEN
      IF result ? 'widget-required' THEN
        result := jsonb_set(result, '{widget-required}',
          to_jsonb(COALESCE((result->>'widget-required')::boolean, false) AND wid = ANY (kept)));
      END IF;
      -- Switched on where Gen1 asks for it and the form had no flag; an input
      -- only, never a read-only display of the same field.
      IF node->>'widget-type' = 'input' AND COALESCE(node->>'widget-readonly', 'false') <> 'true'
         AND ((wid = 'head_count' AND sid LIKE '%livestock%')
         OR (wid IN ('phone_number', 'phone_type') AND sid LIKE '%phone%')
         OR (names AND wid IN ('first_name', 'middle_name'))) THEN
        result := jsonb_set(result, '{widget-required}', 'true'::jsonb);
      END IF;
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE public.g2p_register_sections s
SET section_ui_schema = pg_temp.oan_gen1_required(s.section_ui_schema::jsonb, s.section_id,
  -- The two names are asked where the section already required a person's
  -- name: the farmer's own form and the household members table.
  jsonb_path_exists(s.section_ui_schema::jsonb,
    '$.** ? (@."widget-required" == true && (@."widget-id" == "first_name" || @."column-key" == "first_name"
                                             || @."widget-id" == "last_name" || @."column-key" == "last_name"))'))
WHERE s.section_ui_schema::text LIKE '%widget-required%'
   OR s.section_ui_schema::text LIKE '%"require"%'
   OR s.section_ui_schema::text LIKE '%"phone_number"%'
   OR s.section_ui_schema::text LIKE '%"head_count"%';
