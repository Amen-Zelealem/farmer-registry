-- Render shape_coordinates_json with ParcelShapeWidget (parent-lookup + oan-parcel-shape).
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
