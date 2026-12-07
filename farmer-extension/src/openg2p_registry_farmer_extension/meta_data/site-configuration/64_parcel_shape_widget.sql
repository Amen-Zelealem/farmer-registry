-- The NRLAIS parcel shape column of the Lands table, drawn by OAN's parcel widget.
--
-- shape_coordinates_json is a GeoJSON object. Upstream's table prints a cell that
-- is not being edited with toString(), whatever widget the column names, so the
-- shape read "[object Object]"; only select, date and parent-lookup cells are drawn
-- through a widget when viewed (ui-widgets TableWidget getDisplayValue). The column
-- is therefore a parent-lookup with the "oan-parcel-shape" variant, which OAN's
-- register.ts sends to ParcelShapeWidget (ui/staff-ui/overrides): "Polygon" and a
-- map, in view and in edit. It stays read-only and in the section, so the land
-- service's change requests can still carry it (62_nrlais_land_columns.sql).
--
-- Idempotent: a column already set this way is left alone.

UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_set(s."section_ui_schema"::jsonb, '{panels,0,panels,0,widgets,0,widget-data-columns}',
  (SELECT jsonb_agg(CASE WHEN e.col ->> 'column-key' = 'shape_coordinates_json'
                         THEN e.col || '{"widget": "parent-lookup", "widget-variant": "oan-parcel-shape", "widget-readonly": true}'::jsonb
                         ELSE e.col END ORDER BY e.ord)
   FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}')
        WITH ORDINALITY e(col, ord)))
WHERE s."section_id" = 'farmer_lands'
  AND EXISTS (
    SELECT 1 FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') c
    WHERE c ->> 'column-key' = 'shape_coordinates_json'
      AND (c ->> 'widget' IS DISTINCT FROM 'parent-lookup' OR c ->> 'widget-variant' IS DISTINCT FROM 'oan-parcel-shape'));
