-- ODK and staff forms preserve every selected answer. These are additive OAN
-- JSON columns; existing singular fields and their history remain unchanged.
-- Native migration creates columns before this metadata seed is applied.
DO $backfill$
DECLARE item record; table_name text;
BEGIN
  FOR item IN SELECT * FROM (VALUES
      ('farmers', 'source_of_income', 'income_sources'),
      ('farm_inputs', 'water_source', 'water_sources'),
      ('farm_inputs', 'livestock_water_source', 'livestock_water_sources'),
      ('farm_inputs', 'machinery_type', 'machinery_types'),
      ('farm_inputs', 'finance_access_type', 'finance_access_types')
    ) fields(suffix, old_field, new_field)
  LOOP
    FOREACH table_name IN ARRAY ARRAY['g2p_register_' || item.suffix,
        'g2p_register_history_' || item.suffix, 'g2p_intake_form_' || item.suffix]
    LOOP
      EXECUTE format('UPDATE %I SET %I = json_build_array(%I) WHERE %I IS NULL AND %I IS NOT NULL AND %I::text <> %L',
          table_name, item.new_field, item.old_field, item.new_field,
          item.old_field, item.old_field, '');
    END LOOP;
  END LOOP;
END $backfill$;
