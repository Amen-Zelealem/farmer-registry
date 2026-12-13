-- Lands table: the certificate gets a Preview, as the parcel shape gets View map.
--
-- The table draws a cell's widget only for "select" and "parent-lookup" columns
-- (any other cell is its text), so the certificate becomes a parent-lookup variant,
-- as the parcel shape is (64_parcel_shape_widget.sql):
--   certificate_storage_id  "oan-land-certificate": "Attached" with Preview in the table,
--                           the file cell with Preview in the row's dialog
--                           (ui/staff-ui/overrides/src/oan/widgets/LandCertificateWidget.tsx).
-- Idempotent.
UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_set(s."section_ui_schema"::jsonb, '{panels,0,panels,0,widgets,0,widget-data-columns}',
  (SELECT jsonb_agg(CASE WHEN e.col ->> 'column-key' = 'certificate_storage_id'
                         THEN (e.col - 'widget-data-format')
                              || '{"widget": "parent-lookup", "widget-variant": "oan-land-certificate"}'::jsonb
                         ELSE e.col END ORDER BY e.ord)
   FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}')
        WITH ORDINALITY e(col, ord)))
WHERE s."section_id" = 'farmer_lands'
  AND EXISTS (
    SELECT 1 FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') c
    WHERE c ->> 'column-key' = 'certificate_storage_id'
      AND (c ->> 'widget' IS DISTINCT FROM 'parent-lookup' OR c ->> 'widget-variant' IS DISTINCT FROM 'oan-land-certificate'));

UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "land_certificate_title": "Land certificate",
 "land_certificate_preview": "Preview",
 "land_certificate_attached": "Attached",
 "land_certificate_close": "Close",
 "land_certificate_open": "Open in a new tab",
 "land_certificate_loading": "Loading…",
 "land_certificate_unavailable": "The certificate could not be opened. Try again later.",
 "land_certificate_no_preview": "This file type has no preview."
}'::jsonb)::json
WHERE "language_code" = 'en';
