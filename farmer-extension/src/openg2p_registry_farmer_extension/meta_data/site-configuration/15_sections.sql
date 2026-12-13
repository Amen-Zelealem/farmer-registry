-- OAN sections that upstream has no counterpart for. 20_layout.sql attaches
-- them.
--
--   farmer_phones         the farmer's phone numbers (FarmerPhone), each with
--                         whether it is the farmer's own phone; the farmer's
--                         has_personal_phone follows (derivations.py)
--   farmer_email          the farmer's email address, beside the phone numbers
--   farmer_land_summary   the farmer's land totals, derived, read only
--   farmer_enumerator     who collected the record, where and when, read
--                         only: filled from the submission and the
--                         enumerator's device, never typed
--   farmer_data_migration the data migration related fields, read only, below
--                         the documents: the farmer's, then the lands' NRLAIS
--                         check and the phones' collection date

-- Sections of OAN's own, written out. A table section belongs to the child
-- register (is_list); a read-only section has "section-editable": false.
-- Phone columns are not required: a required column makes the whole table
-- mandatory, and a phone is not required of every farmer.
WITH sections (section_id, section_register_id, mnemonic, description, is_list, weightage, ui) AS (
  VALUES
  ('farmer_phones', 'c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f', 'farmer_phones', 'Farmer phone numbers', true, 5,
   '{"section-id": "farmer_phones", "section-title": "phone_numbers", "section-editable": true,
     "panels": [{"panel-id": "farmer_phones_row", "panel-orientation": "horizontal", "panels": [
       {"panel-id": "farmer_phones_col_1", "panel-column-span": 3, "panel-orientation": "vertical", "widgets": [
         {"widget": "table", "widget-id": "phones_table", "widget-type": "table", "widget-label": "phone_numbers",
          "widget-readonly": false, "widget-data-path": "c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f.records",
          "widget-data-add-label": "add_phone_number", "widget-data-operations": {"add": true, "edit": true, "remove": true},
          "widget-data-columns": [
            {"widget": "select", "column-key": "is_own_phone", "widget-type": "input", "widget-label": "has_personal_phone",
             "widget-readonly": false, "widget-data-path": "is_own_phone",
             "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}},
            {"widget": "select", "column-key": "phone_type", "widget-type": "input", "widget-label": "phone_type",
             "widget-readonly": false, "widget-data-path": "phone_type",
             "widget-data-source": {"type": "api", "method": "POST", "params": {"attribute_id": "PHONE_NUMBER_TYPE"}, "service": "attributes", "endpoint": "values", "labelKey": "value_display", "valueKey": "value_code"}},
            {"widget": "phone", "column-key": "phone_number", "widget-type": "input", "widget-label": "phone_number",
             "widget-readonly": false, "widget-data-path": "phone_number",
             "widget-data-placeholder": "0912345678", "widget-data-validation": {"maxLength": 20}},
            {"widget": "text", "column-key": "phone_e164", "widget-type": "input", "widget-label": "phone_number_international",
             "widget-readonly": true, "widget-data-path": "phone_e164"},
            {"widget": "text", "column-key": "country_code", "widget-type": "input", "widget-label": "phone_country_code",
             "widget-readonly": false, "widget-data-path": "country_code", "widget-data-placeholder": "ET",
             "widget-data-validation": {"maxLength": 4}},
            {"widget": "select", "column-key": "is_primary", "widget-type": "input", "widget-label": "is_primary",
             "widget-readonly": false, "widget-data-path": "is_primary",
             "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}]}]}]}]}'),

  ('farmer_email', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'farmer_email', 'Farmer email address', false, 0,
   '{"section-id": "farmer_email", "section-title": "farmer_email", "section-editable": true,
     "panels": [{"panel-id": "farmer_email_row", "panel-orientation": "horizontal", "panels": [
       {"panel-id": "farmer_email_col_1", "panel-column-span": 3, "panel-orientation": "vertical", "widgets": [
         {"widget": "text", "widget-id": "email", "widget-type": "input", "widget-label": "email",
          "widget-readonly": false, "widget-required": false, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.email",
          "widget-data-placeholder": "name@example.org",
          "widget-data-validation": {"pattern": "^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+([.][A-Za-z0-9-]+)+$",
                                     "patternMessage": "email_format", "maxLength": 254}}]}]}]}'),

  ('farmer_land_summary', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'farmer_land_summary', 'Farmer land totals', false, 0,
   '{"section-id": "farmer_land_summary", "section-title": "land_summary", "section-editable": false,
     "panels": [{"panel-id": "farmer_land_summary_row", "panel-orientation": "horizontal", "panels": [
       {"panel-id": "farmer_land_summary_col_1", "panel-orientation": "vertical", "widgets": [
         {"widget": "number", "widget-id": "total_land_area", "widget-type": "input", "widget-label": "total_land_area",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.total_land_area",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 2, "decimalSeparator": ".", "thousandSeparator": ","}},
         {"widget": "select", "widget-id": "land_ownership", "widget-type": "input", "widget-label": "land_ownership",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.land_ownership",
          "widget-data-source": {"type": "static", "options": [
            {"label": "Owner", "value": "owner"}, {"label": "Tenant", "value": "tenant"},
            {"label": "Owned and rented", "value": "hybrid"}]}}]},
       {"panel-id": "farmer_land_summary_col_2", "panel-orientation": "vertical", "widgets": [
         {"widget": "number", "widget-id": "total_land_owned_area", "widget-type": "input", "widget-label": "total_land_owned_area",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.total_land_owned_area",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 2, "decimalSeparator": ".", "thousandSeparator": ","}},
         {"widget": "number", "widget-id": "total_land_rent_area", "widget-type": "input", "widget-label": "total_land_rent_area",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.total_land_rent_area",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 2, "decimalSeparator": ".", "thousandSeparator": ","}}]},
       {"panel-id": "farmer_land_summary_col_3", "panel-orientation": "vertical", "widgets": [
         {"widget": "number", "widget-id": "total_land_crop_sharing_area", "widget-type": "input",
          "widget-label": "total_land_crop_sharing_area", "widget-readonly": true,
          "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.total_land_crop_sharing_area",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 2, "decimalSeparator": ".", "thousandSeparator": ","}}]}]}]}'),

  ('farmer_enumerator', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'farmer_enumerator', 'Enumerator details', false, 0,
   '{"section-id": "farmer_enumerator", "section-title": "enumerator", "section-editable": false,
     "panels": [{"panel-id": "farmer_enumerator_row", "panel-orientation": "horizontal", "panels": [
       {"panel-id": "farmer_enumerator_col_1", "panel-orientation": "vertical", "widgets": [
         {"widget": "text", "widget-id": "enumerator_name", "widget-type": "input", "widget-label": "enumerator_name",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_name"},
         {"widget": "text", "widget-id": "enumerator_user_id", "widget-type": "input", "widget-label": "enumerator_user_id",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_user_id"},
         {"widget": "date", "widget-id": "data_collection_date", "widget-type": "input", "widget-label": "data_collection_date",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.data_collection_date",
          "widget-data-format": {"dateFormat": "DD/MM/YYYY"}}]},
       {"panel-id": "farmer_enumerator_col_2", "panel-orientation": "vertical", "widgets": [
         {"widget": "number", "widget-id": "enumerator_latitude", "widget-type": "input", "widget-label": "enumerator_latitude",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_latitude",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 6, "decimalSeparator": ".", "thousandSeparator": ","}},
         {"widget": "number", "widget-id": "enumerator_longitude", "widget-type": "input", "widget-label": "enumerator_longitude",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_longitude",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 6, "decimalSeparator": ".", "thousandSeparator": ","}}]},
       {"panel-id": "farmer_enumerator_col_3", "panel-orientation": "vertical", "widgets": [
         {"widget": "number", "widget-id": "enumerator_altitude", "widget-type": "input", "widget-label": "enumerator_altitude",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_altitude",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 1, "decimalSeparator": ".", "thousandSeparator": ","}},
         {"widget": "number", "widget-id": "enumerator_accuracy", "widget-type": "input", "widget-label": "enumerator_accuracy",
          "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enumerator_accuracy",
          "widget-data-format": {"numericType": "decimal", "decimalPlaces": 1, "decimalSeparator": ".", "thousandSeparator": ","}}]}]}]}'),

  -- Data migration related fields: what the data migration and the integrations
  -- (NRLAIS through the Land API service, the external records import) set on the
  -- record, read only and not part of the completion score. One section below the
  -- documents: the farmer's own values, then the lands' NRLAIS check and the
  -- phones' collection date, each a read-only table of the same records the
  -- Lands and Phones tables hold.
  ('farmer_data_migration', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'farmer_data_migration', 'Data migration related fields', false, 0,
   '{"section-id": "farmer_data_migration", "section-title": "farmer_data_migration", "section-editable": false, "panels": [{"panel-id": "farmer_data_migration_body", "panel-orientation": "vertical", "panels": [{"panel-id": "farmer_data_migration_row", "panel-orientation": "horizontal", "panels": [{"panel-id": "farmer_data_migration_col_1", "panel-orientation": "vertical", "widgets": [{"widget": "text", "widget-id": "legacy_id", "widget-type": "input", "widget-label": "legacy_id", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.legacy_id", "widget-data-validation": {"maxLength": 64}}, {"widget": "text", "widget-id": "legacy_farmer_id", "widget-type": "input", "widget-label": "legacy_farmer_id", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.legacy_farmer_id"}, {"widget": "text", "widget-id": "psut", "widget-type": "input", "widget-label": "psut", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.psut", "widget-data-validation": {"maxLength": 100}}, {"widget": "text", "widget-id": "import_sources", "widget-type": "input", "widget-label": "import_sources", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.import_sources"}, {"widget": "text", "widget-id": "rid_status", "widget-type": "input", "widget-label": "rid_status", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.rid_status"}, {"widget": "text", "widget-id": "rid_description", "widget-type": "input", "widget-label": "rid_description", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.rid_description"}, {"widget": "date", "widget-id": "rid_expiry_date", "widget-type": "input", "widget-label": "rid_expiry_date", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.rid_expiry_date", "widget-data-format": {"dateFormat": "DD/MM/YYYY"}}]}, {"panel-id": "farmer_data_migration_col_2", "panel-orientation": "vertical", "widgets": [{"widget": "select", "widget-id": "fayda_validated", "widget-type": "input", "widget-label": "fayda_validated", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.fayda_validated", "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}, {"widget": "text", "widget-id": "fayda_response", "widget-type": "input", "widget-label": "fayda_response", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.fayda_response"}, {"widget": "text", "widget-id": "foundational_id_status", "widget-type": "input", "widget-label": "foundational_id_status", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.foundational_id_status"}, {"widget": "date", "widget-id": "foundational_id_expiry_date", "widget-type": "input", "widget-label": "foundational_id_expiry_date", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.foundational_id_expiry_date", "widget-data-format": {"dateFormat": "DD/MM/YYYY"}}, {"widget": "text", "widget-id": "foundational_id_description", "widget-type": "input", "widget-label": "foundational_id_description", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.foundational_id_description"}]}, {"panel-id": "farmer_data_migration_col_3", "panel-orientation": "vertical", "widgets": [{"widget": "text", "widget-id": "enrichment_status", "widget-type": "input", "widget-label": "enrichment_status", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enrichment_status"}, {"widget": "text", "widget-id": "enrichment_remark", "widget-type": "input", "widget-label": "enrichment_remark", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.enrichment_remark"}, {"widget": "select", "widget-id": "is_orphan", "widget-type": "input", "widget-label": "is_orphan", "widget-readonly": true, "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.is_orphan", "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}]}]}, {"panel-id": "farmer_data_migration_lands", "panel-orientation": "vertical", "widgets": [{"widget": "table", "widget-id": "data_migration_lands_table", "widget-type": "table", "widget-label": "lands", "widget-readonly": true, "widget-data-path": "493153d5-07ef-4743-8efd-07f4099772b9.records", "widget-data-operations": {"add": false, "edit": false, "remove": false}, "widget-data-columns": [{"widget": "text", "column-key": "land_id", "widget-type": "input", "widget-label": "land_id", "widget-readonly": true, "widget-data-path": "land_id"}, {"widget": "text", "column-key": "nrlais_status", "widget-type": "input", "widget-label": "nrlais_status", "widget-readonly": true, "widget-data-path": "nrlais_status"}, {"widget": "text", "column-key": "nrlais_checked_at", "widget-type": "input", "widget-label": "nrlais_checked_at", "widget-readonly": true, "widget-data-path": "nrlais_checked_at"}]}]}, {"panel-id": "farmer_data_migration_phones", "panel-orientation": "vertical", "widgets": [{"widget": "table", "widget-id": "data_migration_phones_table", "widget-type": "table", "widget-label": "phone_numbers", "widget-readonly": true, "widget-data-path": "c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f.records", "widget-data-operations": {"add": false, "edit": false, "remove": false}, "widget-data-columns": [{"widget": "text", "column-key": "phone_number", "widget-type": "input", "widget-label": "phone_number", "widget-readonly": true, "widget-data-path": "phone_number"}, {"widget": "date", "column-key": "date_collected", "widget-type": "input", "widget-label": "date_collected", "widget-readonly": true, "widget-data-path": "date_collected", "widget-data-format": {"dateFormat": "DD/MM/YYYY"}}]}]}]}]}')
)
INSERT INTO "public"."g2p_register_sections" (
  "register_id", "section_id", "section_register_id", "is_core_section", "section_mnemonic",
  "section_description", "documents_required", "no_of_verifications_required", "is_list",
  "section_weightage", "section_ui_schema", "cr_auto_approve_for_bene_portal",
  "cr_auto_approve_for_agent_portal", "cr_auto_approve_for_staff_portal", "cr_auto_approve_for_partner")
SELECT 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', section_id, section_register_id, false, mnemonic,
       description, false, 0, is_list, weightage, ui::jsonb, false, false, false, false
FROM sections
ON CONFLICT ("section_id") DO UPDATE SET
  "register_id" = EXCLUDED."register_id", "section_register_id" = EXCLUDED."section_register_id",
  "section_mnemonic" = EXCLUDED."section_mnemonic", "section_description" = EXCLUDED."section_description",
  "is_list" = EXCLUDED."is_list", "section_weightage" = EXCLUDED."section_weightage",
  "section_ui_schema" = EXCLUDED."section_ui_schema";

-- Apply after both derived and OAN-only sections exist. Walking the full JSON
-- also covers dates in table columns (household members and child registers).
-- Every entered date uses upstream's date widget in the Ethiopian calendar
-- ("widget-data-format": {"calendar": "ethiopic"}, registry-widgets
-- 1.1.9-dev.17 on the platform 1.2 branch). The stored value stays the
-- Gregorian ISO date. Read-only dates keep the Gregorian display.
CREATE OR REPLACE FUNCTION pg_temp.oan_ethiopian_dates(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.oan_ethiopian_dates(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_ethiopian_dates(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    -- Metadata seeded before the native calendar used an OAN widget variant
    -- and table-cell alias; both go back to the native date widget.
    IF result->>'widget' = 'oan-ethiopian-date-input' THEN
      result := result || '{"widget": "date"}'::jsonb;
    END IF;
    IF result->>'widget-variant' = 'ethiopian' THEN
      result := result - 'widget-variant';
    END IF;
    IF result->>'widget' IN ('date', 'oan-next-due-date')
       AND COALESCE((result->>'widget-readonly')::boolean, false) = false THEN
      result := jsonb_set(result, '{widget-data-format}',
        CASE WHEN jsonb_typeof(result->'widget-data-format') = 'object'
             THEN result->'widget-data-format' ELSE '{}'::jsonb END
        || '{"calendar": "ethiopic"}'::jsonb);
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET section_ui_schema = pg_temp.oan_ethiopian_dates(section_ui_schema)
WHERE section_ui_schema IS NOT NULL;
