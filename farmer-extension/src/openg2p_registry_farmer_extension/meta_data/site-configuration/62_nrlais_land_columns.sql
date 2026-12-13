-- Read-only NRLAIS columns on the Lands table (status, checked-at, parcel shape).
UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_set(s."section_ui_schema"::jsonb, '{panels,0,panels,0,widgets,0,widget-data-columns}',
  (s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') || COALESCE((
    SELECT jsonb_agg(n.col ORDER BY n.ord)
    FROM jsonb_array_elements('[
      {"widget": "text", "column-key": "nrlais_status", "widget-type": "input", "widget-label": "nrlais_status",
       "widget-readonly": true, "widget-data-path": "nrlais_status"},
      {"widget": "text", "column-key": "nrlais_checked_at", "widget-type": "input", "widget-label": "nrlais_checked_at",
       "widget-readonly": true, "widget-data-path": "nrlais_checked_at"},
      {"widget": "text", "column-key": "shape_type", "widget-type": "input", "widget-label": "shape_type",
       "widget-readonly": true, "widget-data-path": "shape_type"},
      {"widget": "oan-parcel-shape", "column-key": "shape_coordinates_json", "widget-type": "input",
       "widget-label": "shape_coordinates_json", "widget-readonly": true, "widget-data-path": "shape_coordinates_json"}
    ]'::jsonb) WITH ORDINALITY n(col, ord)
    WHERE NOT EXISTS (
      SELECT 1 FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') c
      WHERE c ->> 'column-key' = n.col ->> 'column-key')), '[]'::jsonb))
WHERE s."section_id" = 'farmer_lands'
  AND jsonb_typeof(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') = 'array';

UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_set(s."section_ui_schema"::jsonb, '{panels,0,panels,0,widgets,0,widget-data-columns}',
  (SELECT jsonb_agg(CASE WHEN e.col ->> 'column-key' = 'shape_coordinates_json' AND e.col ->> 'widget' = 'text'
                         THEN jsonb_set(e.col, '{widget}', '"oan-parcel-shape"') ELSE e.col END ORDER BY e.ord)
   FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}')
        WITH ORDINALITY e(col, ord)))
WHERE s."section_id" = 'farmer_lands'
  AND EXISTS (
    SELECT 1 FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') c
    WHERE c ->> 'column-key' = 'shape_coordinates_json' AND c ->> 'widget' = 'text');

UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "nrlais_status": "NRLAIS status",
 "nrlais_checked_at": "NRLAIS checked",
 "shape_type": "Parcel shape type",
 "shape_coordinates_json": "Parcel shape (from NRLAIS)"
}'::jsonb)::json
WHERE "language_code" = 'en';
