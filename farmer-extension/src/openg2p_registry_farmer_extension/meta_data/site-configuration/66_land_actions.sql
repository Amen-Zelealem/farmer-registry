-- Lands table: the certificate gets Preview, and an Actions column gets Validate.
--
-- The table draws a cell's widget only for "select" and "parent-lookup" columns
-- (any other cell is its text), so both are parent-lookup variants, as the parcel
-- shape is (64_parcel_shape_widget.sql):
--   certificate_storage_id  "oan-land-certificate": "Attached" with Preview in the table,
--                           the file cell with Preview in the row's dialog
--                           (ui/staff-ui/overrides/src/oan/widgets/LandCertificateWidget.tsx).
--   internal_record_id      "oan-land-actions": Validate looks the land up in NRLAIS again
--                           (LandActionsWidget.tsx, land_validate.py). Read only; a row not
--                           saved yet has no id and cannot be validated.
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

UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_set(s."section_ui_schema"::jsonb, '{panels,0,panels,0,widgets,0,widget-data-columns}',
  (s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') ||
  '[{"widget": "parent-lookup", "widget-variant": "oan-land-actions", "column-key": "internal_record_id",
     "widget-type": "input", "widget-label": "land_actions", "widget-readonly": true,
     "widget-data-path": "internal_record_id"}]'::jsonb)
WHERE s."section_id" = 'farmer_lands'
  AND jsonb_typeof(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') = 'array'
  AND NOT EXISTS (
    SELECT 1 FROM jsonb_array_elements(s."section_ui_schema"::jsonb #> '{panels,0,panels,0,widgets,0,widget-data-columns}') c
    WHERE c ->> 'column-key' = 'internal_record_id');

UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "land_actions": "Actions",
 "land_validate": "Validate",
 "land_validating": "Checking NRLAIS…",
 "land_validate_save_first": "Save the land first",
 "land_validate_reload": "Reload",
 "land_validate_failed": "The land could not be validated. Try again later.",
 "land_validate_valid": "Valid in NRLAIS.",
 "land_validate_invalid": "Not found in NRLAIS.",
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
