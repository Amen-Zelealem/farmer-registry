-- Farmer's tables add and edit their rows in a dialog, as the Crop and
-- Livestock registries' tables do.
--
-- The widget package's inline table keeps a row being added under fixed widget
-- ids. Pressing Add Record again while that row is open resets those ids,
-- which also drops the options its dropdowns loaded, and reopens the row under
-- the same ids, so the dropdowns stay empty (only "Select"). The dialog table
-- gives every opening its own ids, so its dropdowns always load. Rows are
-- saved the same way by both (a list of rows with edit_action ADD, UPDATE or
-- DELETE), so stored records and the server's checks are unaffected.
--
-- Every widget "table" becomes a "dialog-table"; nothing else in the section
-- changes. A dialog passes its columns to the widgets without
-- "widget-data-options", so the land certificate's file limits (accept,
-- maxSize) are also copied to "oan-file-options", which the OAN file cell
-- reads (ui/staff-ui/overrides/src/oan/widgets/FileCellWidget.tsx), for the
-- certificate's widget too (65_land_certificate_preview.sql).
-- Idempotent.
CREATE OR REPLACE FUNCTION pg_temp.oan_table_as_dialog(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.oan_table_as_dialog(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_table_as_dialog(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF node->>'widget' = 'table' THEN
      result := result || '{"widget": "dialog-table", "widget-type": "dialog-table"}'::jsonb;
    END IF;
    IF (node->>'widget' = 'oan-file-cell' OR node->>'widget-variant' = 'oan-land-certificate')
       AND jsonb_typeof(node->'widget-data-options') = 'object' THEN
      result := result || jsonb_build_object('oan-file-options', node->'widget-data-options');
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE public.g2p_register_sections
SET section_ui_schema = pg_temp.oan_table_as_dialog(section_ui_schema::jsonb)
WHERE jsonb_path_exists(section_ui_schema::jsonb, 'lax $.** ? (@.widget == "table")');
