-- Master Data codes: the ETH-OAN pack renamed the codes of the lists below to
-- the Gen1 codes (openg2p-data scripts/packs/sources/gen1_alignment/crosswalk.csv;
-- this registry pins it in docker/db-seed/Dockerfile). This file moves what the
-- registry already holds to the new codes:
--
-- 1. coded columns of the register, history and intake tables (a JSON array
--    column element by element);
-- 2. change request payloads, so a request made before and approved after the
--    move writes the new codes too;
-- 3. display text: every translation keyed by an old code is copied to its new
--    code, in every language, unless the new key has text already. It sorts
--    before 88_readable_text_checks.sql, which checks those keys.
--
-- The lists, codes and columns are register_domain/codelists.py (RENAMED,
-- BY_GENDER, STORED); tests/test_codelist_codes.py checks this file against it. Only an
-- old code is ever rewritten, so a replay changes nothing. A table or column
-- that does not exist yet is skipped.

CREATE TEMP TABLE codelist_renamed (list_id text, old_code text, new_code text, PRIMARY KEY (list_id, old_code));
INSERT INTO codelist_renamed (list_id, old_code, new_code) VALUES
  ('CROP_COMMODITY', 'CROP_MAIZE', 'maize'),
  ('CROP_COMMODITY', 'CROP_TEFF', 'teff'),
  ('CROP_COMMODITY', 'CROP_MALT_BARLEY', 'malt_barley'),
  ('CROP_COMMODITY', 'CROP_BARLEY', 'food_barley'),
  ('CROP_COMMODITY', 'CROP_SORGHUM', 'sorghum'),
  ('CROP_COMMODITY', 'CROP_RICE', 'rice'),
  ('CROP_COMMODITY', 'CROP_FINGER_MILLET', 'finger_millet'),
  ('CROP_COMMODITY', 'CROP_FABA_BEAN', 'faba_bean'),
  ('CROP_COMMODITY', 'CROP_FIELD_PEA', 'field_pea'),
  ('CROP_COMMODITY', 'CROP_HARICOT_BEAN', 'haricot_bean'),
  ('CROP_COMMODITY', 'CROP_SOYBEAN', 'soybean'),
  ('CROP_COMMODITY', 'CROP_CHICKPEA', 'chickpea'),
  ('CROP_COMMODITY', 'CROP_LENTIL', 'lentil'),
  ('CROP_COMMODITY', 'CROP_NOUG', 'nug'),
  ('CROP_COMMODITY', 'CROP_SESAME', 'sesame'),
  ('CROP_COMMODITY', 'CROP_AVOCADO', 'avocado'),
  ('CROP_COMMODITY', 'CROP_BANANA', 'banana'),
  ('CROP_COMMODITY', 'CROP_MANGO', 'mango'),
  ('CROP_COMMODITY', 'CROP_PAPAYA', 'papaya'),
  ('CROP_COMMODITY', 'CROP_PINEAPPLE', 'pineapple'),
  ('CROP_COMMODITY', 'CROP_TOMATO', 'tomato'),
  ('CROP_COMMODITY', 'CROP_ONION', 'onion'),
  ('CROP_COMMODITY', 'CROP_CABBAGE', 'cabbage'),
  ('CROP_COMMODITY', 'CROP_CARROT', 'carrot'),
  ('CROP_COMMODITY', 'CROP_GARLIC', 'garlic'),
  ('CROP_COMMODITY', 'CROP_SHALLOT', 'shallot'),
  ('CROP_COMMODITY', 'CROP_PEPPER', 'pepper'),
  ('CROP_COMMODITY', 'CROP_POTATO', 'potato'),
  ('CROP_COMMODITY', 'CROP_SWEET_POTATO', 'sweet_potato'),
  ('CROP_COMMODITY', 'CROP_ENSET', 'enset'),
  ('CROP_COMMODITY', 'CROP_TARO', 'taro'),
  ('CROP_COMMODITY', 'CROP_YAM', 'yam'),
  ('CROP_COMMODITY', 'CROP_CASSAVA', 'cassava'),
  ('CROP_COMMODITY', 'CROP_COFFEE', 'coffee'),
  ('CROP_COMMODITY', 'CROP_GINGER', 'ginger'),
  ('CROP_COMMODITY', 'CROP_TURMERIC', 'turmeric'),
  ('CROP_COMMODITY', 'CROP_CARDAMOM', 'cardamom'),
  ('CROP_COMMODITY', 'CROP_KORARIMA', 'korerima'),
  ('CROP_COMMODITY', 'CROP_FENUGREEK', 'fenugreek'),
  ('CROP_COMMODITY', 'CROP_BLACK_PEPPER', 'black_pepper'),
  ('CROP_COMMODITY', 'CROP_SUNFLOWER', 'sunflower'),
  ('EDUCATION_LEVEL', 'ILLITERATE', 'illiterate'),
  ('EDUCATION_LEVEL', 'CAN_READ_AND_WRITE', 'read_write'),
  ('EDUCATION_LEVEL', 'BASIC', 'basic'),
  ('EDUCATION_LEVEL', 'INTERMEDIARY', 'intermediary'),
  ('EDUCATION_LEVEL', 'HIGHER_EDUCATION', 'higher_education'),
  ('FARMER_CLUSTER_ROLE', 'LEAD', 'lead'),
  ('FARMER_CLUSTER_ROLE', 'DEPUTY', 'deputy'),
  ('FARMER_CLUSTER_ROLE', 'SECRETARY', 'secretary'),
  ('FARMER_CLUSTER_ROLE', 'ACCOUNTANT', 'accountant'),
  ('FARMER_CLUSTER_ROLE', 'MEMBER', 'member'),
  ('FARMING_TYPE', 'CROP', 'crop_farming'),
  ('FARMING_TYPE', 'LIVESTOCK', 'livestock_farming'),
  ('FARMING_TYPE', 'MIXED', 'mixed_farming'),
  ('FARM_MACHINERY', 'MACH_TRACTOR', 'tractor'),
  ('FARM_MACHINERY', 'MACH_COMBINE', 'combine_harvester'),
  ('FARM_MACHINERY', 'MACH_ROW_PLANTER', 'planter'),
  ('FARM_MACHINERY', 'MACH_THRESHER', 'multi_crop_trasher'),
  ('FINANCE_ACCESS_TYPE', 'LOAN', 'loan'),
  ('FINANCE_ACCESS_TYPE', 'INSURANCE', 'insurance'),
  ('FINANCE_ACCESS_TYPE', 'SAVING', 'saving'),
  ('FINANCE_ACCESS_TYPE', 'DIGITAL_BANKING', 'digital_banking'),
  ('GENDER', 'MALE', 'Male'),
  ('GENDER', 'FEMALE', 'Female'),
  ('LAND_OWNERSHIP_SUMMARY', 'OWNER', 'owner'),
  ('LAND_OWNERSHIP_SUMMARY', 'TENANT', 'tenant'),
  ('LAND_OWNERSHIP_SUMMARY', 'HYBRID', 'hybrid'),
  ('LAND_OWNERSHIP_TYPE', 'OWNER', 'owner'),
  ('LAND_OWNERSHIP_TYPE', 'TENANT', 'tenant'),
  ('LAND_OWNERSHIP_TYPE', 'CROP_SHARE', 'crop_share'),
  ('LANGUAGE', 'AMHARIC', 'Amharic'),
  ('LANGUAGE', 'AFAAN_OROMO', 'Afaan Oromoo'),
  ('LANGUAGE', 'TIGRINYA', 'Tigrinya'),
  ('LANGUAGE', 'SIDAAMU_AFOO', 'Sidamo'),
  ('LANGUAGE', 'AFAR', 'Afar'),
  ('LANGUAGE', 'SOMALI', 'Somali'),
  ('LANGUAGE', 'GURAGIGNA', 'Gurage'),
  ('LANGUAGE', 'WOLAYTTA', 'Wolaytta'),
  ('LANGUAGE', 'HADIYYISA', 'Hadiyya'),
  ('LANGUAGE', 'GEDEO', 'Gedeo'),
  ('LANGUAGE', 'GAMO', 'Gamo'),
  ('LANGUAGE', 'SILTE', 'Silte'),
  ('LANGUAGE', 'KAFI_NOONOO', 'Kafa'),
  ('LANGUAGE', 'OTHER', 'Other'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_FMD', 'fmd'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_CBPP', 'cbpp'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_LSD', 'lsd'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_ANTHRAX', 'anthrax'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_BLACKLEG', 'blackleg'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_BOVINE_TB', 'bovine_tuberculosis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_MASTITIS', 'mastitis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_INTERNAL_PARASITES', 'endoparasitosis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_EXTERNAL_PARASITES', 'ectoparasitosis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_PPR', 'ppr'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_SHEEP_GOAT_POX', 'sgp'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_CCPP', 'ccpp'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_FOOT_ROT', 'foot_rot'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_BRUCELLOSIS', 'brucellosis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_TRYPANOSOMIASIS', 'trypanosomiasis'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_CAMEL_POX', 'camel_pox'),
  ('LIVESTOCK_DISEASE', 'LIVESTOCK_DISEASE_AFRICAN_HORSE_SICKNESS', 'african_horse_sickness'),
  ('LIVESTOCK_TYPE', 'LSTK_CATTLE', 'cattle'),
  ('LIVESTOCK_TYPE', 'LSTK_CAMEL', 'camel'),
  ('LIVESTOCK_TYPE', 'LSTK_SHEEP', 'sheep'),
  ('LIVESTOCK_TYPE', 'LSTK_GOAT', 'goat'),
  ('LIVESTOCK_TYPE', 'LSTK_CHICKEN', 'chicken'),
  ('LIVESTOCK_TYPE', 'LSTK_DONKEY', 'donkey'),
  ('LIVESTOCK_TYPE', 'LSTK_HORSE', 'horse'),
  ('LIVESTOCK_TYPE', 'LSTK_MULE', 'mule'),
  ('MARITAL_STATUS', 'SINGLE', 'single'),
  ('MARITAL_STATUS', 'MARRIED', 'married'),
  ('MARITAL_STATUS', 'DIVORCED', 'divorced'),
  ('MARITAL_STATUS', 'WIDOWED', 'widowed'),
  ('PHONE_NUMBER_TYPE', 'PRIMARY', 'primary'),
  ('PHONE_NUMBER_TYPE', 'SECONDARY', 'secondary'),
  ('PHONE_NUMBER_TYPE', 'OTHER', 'other'),
  ('RELATIONSHIP_TO_HEAD', 'SELF', 'Head'),
  ('RELATIONSHIP_TO_HEAD', 'OTHER_RELATIVE', 'Other'),
  ('SOURCE_OF_INCOME', 'SOI_CROP_PRODUCTION', 'crop'),
  ('SOURCE_OF_INCOME', 'SOI_LIVESTOCK_PRODUCTION', 'livestock'),
  ('SOURCE_OF_INCOME', 'SOI_GOVERNMENT_NGO_SUPPORT', 'gov_ngo'),
  ('SOURCE_OF_INCOME', 'SOI_OTHERS', 'other'),
  ('WATER_SOURCE', 'WS_RAINFED', 'rainfall'),
  ('WATER_SOURCE', 'WS_IRRIGATION_GROUND', 'irrigation_ground'),
  ('WATER_SOURCE', 'WS_IRRIGATION_SURFACE', 'irrigation_surface'),
  ('WATER_SOURCE', 'WS_WELL_GROUND', 'well_water'),
  ('WATER_SOURCE', 'WS_WATER_HARVESTING', 'water_harvesting'),
  ('WATER_SOURCE', 'WS_SURFACE_WATER', 'surface_water')
ON CONFLICT DO NOTHING;

CREATE TEMP TABLE codelist_stored (column_name text, list_id text, register text, PRIMARY KEY (column_name, register));
INSERT INTO codelist_stored (column_name, list_id, register) VALUES
  ('gender', 'GENDER', 'farmers'),
  ('gender', 'GENDER', 'household_members'),
  ('marital_status', 'MARITAL_STATUS', 'farmers'),
  ('marital_status', 'MARITAL_STATUS', 'household_members'),
  ('education_level', 'EDUCATION_LEVEL', 'farmers'),
  ('education_level', 'EDUCATION_LEVEL', 'household_members'),
  ('relationship_to_the_head', 'RELATIONSHIP_TO_HEAD', 'household_members'),
  ('source_of_income', 'SOURCE_OF_INCOME', 'farmers'),
  ('income_sources', 'SOURCE_OF_INCOME', 'farmers'),
  ('language_spoken', 'LANGUAGE', 'farmers'),
  ('local_language', 'LANGUAGE', 'farmers'),
  ('mother_tongue', 'LANGUAGE', 'farmers'),
  ('farming_type', 'FARMING_TYPE', 'farmers'),
  ('farming_type', 'FARMING_TYPE', 'lands'),
  ('land_ownership', 'LAND_OWNERSHIP_SUMMARY', 'farmers'),
  ('land_ownership_type', 'LAND_OWNERSHIP_TYPE', 'lands'),
  ('phone_type', 'PHONE_NUMBER_TYPE', 'farmer_phones'),
  ('farmer_cluster_role', 'FARMER_CLUSTER_ROLE', 'membership_details'),
  ('primary_commodity', 'CROP_COMMODITY', 'membership_details'),
  ('commodity', 'CROP_COMMODITY', 'crops'),
  ('livestock_type', 'LIVESTOCK_TYPE', 'livestocks'),
  ('disease_type', 'LIVESTOCK_DISEASE', 'livestocks'),
  ('water_source', 'WATER_SOURCE', 'farm_inputs'),
  ('water_sources', 'WATER_SOURCE', 'crops'),
  ('water_sources', 'WATER_SOURCE', 'farm_inputs'),
  ('water_sources', 'WATER_SOURCE', 'livestocks'),
  ('livestock_water_source', 'WATER_SOURCE', 'farm_inputs'),
  ('livestock_water_sources', 'WATER_SOURCE', 'farm_inputs'),
  ('machinery_type', 'FARM_MACHINERY', 'farm_inputs'),
  ('machinery_types', 'FARM_MACHINERY', 'farm_inputs'),
  ('finance_access_type', 'FINANCE_ACCESS_TYPE', 'farm_inputs'),
  ('finance_access_types', 'FINANCE_ACCESS_TYPE', 'farm_inputs')
ON CONFLICT DO NOTHING;

CREATE TEMP TABLE codelist_labels (old_code text, new_code text, PRIMARY KEY (old_code, new_code));
INSERT INTO codelist_labels (old_code, new_code) VALUES
  ('ACCOUNTANT', 'accountant'),
  ('AFAAN_OROMO', 'Afaan Oromoo'),
  ('AFAR', 'Afar'),
  ('AMHARIC', 'Amharic'),
  ('BASIC', 'basic'),
  ('CAN_READ_AND_WRITE', 'read_write'),
  ('CROP', 'crop_farming'),
  ('CROP_AVOCADO', 'avocado'),
  ('CROP_BANANA', 'banana'),
  ('CROP_BARLEY', 'food_barley'),
  ('CROP_BLACK_PEPPER', 'black_pepper'),
  ('CROP_CABBAGE', 'cabbage'),
  ('CROP_CARDAMOM', 'cardamom'),
  ('CROP_CARROT', 'carrot'),
  ('CROP_CASSAVA', 'cassava'),
  ('CROP_CHICKPEA', 'chickpea'),
  ('CROP_COFFEE', 'coffee'),
  ('CROP_ENSET', 'enset'),
  ('CROP_FABA_BEAN', 'faba_bean'),
  ('CROP_FENUGREEK', 'fenugreek'),
  ('CROP_FIELD_PEA', 'field_pea'),
  ('CROP_FINGER_MILLET', 'finger_millet'),
  ('CROP_GARLIC', 'garlic'),
  ('CROP_GINGER', 'ginger'),
  ('CROP_HARICOT_BEAN', 'haricot_bean'),
  ('CROP_KORARIMA', 'korerima'),
  ('CROP_LENTIL', 'lentil'),
  ('CROP_MAIZE', 'maize'),
  ('CROP_MALT_BARLEY', 'malt_barley'),
  ('CROP_MANGO', 'mango'),
  ('CROP_NOUG', 'nug'),
  ('CROP_ONION', 'onion'),
  ('CROP_PAPAYA', 'papaya'),
  ('CROP_PEPPER', 'pepper'),
  ('CROP_PINEAPPLE', 'pineapple'),
  ('CROP_POTATO', 'potato'),
  ('CROP_RICE', 'rice'),
  ('CROP_SESAME', 'sesame'),
  ('CROP_SHALLOT', 'shallot'),
  ('CROP_SHARE', 'crop_share'),
  ('CROP_SORGHUM', 'sorghum'),
  ('CROP_SOYBEAN', 'soybean'),
  ('CROP_SUNFLOWER', 'sunflower'),
  ('CROP_SWEET_POTATO', 'sweet_potato'),
  ('CROP_TARO', 'taro'),
  ('CROP_TEFF', 'teff'),
  ('CROP_TOMATO', 'tomato'),
  ('CROP_TURMERIC', 'turmeric'),
  ('CROP_YAM', 'yam'),
  ('DEPUTY', 'deputy'),
  ('DIGITAL_BANKING', 'digital_banking'),
  ('DIVORCED', 'divorced'),
  ('FEMALE', 'Female'),
  ('GAMO', 'Gamo'),
  ('GEDEO', 'Gedeo'),
  ('GURAGIGNA', 'Gurage'),
  ('HADIYYISA', 'Hadiyya'),
  ('HIGHER_EDUCATION', 'higher_education'),
  ('HYBRID', 'hybrid'),
  ('ILLITERATE', 'illiterate'),
  ('INSURANCE', 'insurance'),
  ('INTERMEDIARY', 'intermediary'),
  ('KAFI_NOONOO', 'Kafa'),
  ('LEAD', 'lead'),
  ('LIVESTOCK', 'livestock_farming'),
  ('LIVESTOCK_DISEASE_AFRICAN_HORSE_SICKNESS', 'african_horse_sickness'),
  ('LIVESTOCK_DISEASE_ANTHRAX', 'anthrax'),
  ('LIVESTOCK_DISEASE_BLACKLEG', 'blackleg'),
  ('LIVESTOCK_DISEASE_BOVINE_TB', 'bovine_tuberculosis'),
  ('LIVESTOCK_DISEASE_BRUCELLOSIS', 'brucellosis'),
  ('LIVESTOCK_DISEASE_CAMEL_POX', 'camel_pox'),
  ('LIVESTOCK_DISEASE_CBPP', 'cbpp'),
  ('LIVESTOCK_DISEASE_CCPP', 'ccpp'),
  ('LIVESTOCK_DISEASE_EXTERNAL_PARASITES', 'ectoparasitosis'),
  ('LIVESTOCK_DISEASE_FMD', 'fmd'),
  ('LIVESTOCK_DISEASE_FOOT_ROT', 'foot_rot'),
  ('LIVESTOCK_DISEASE_INTERNAL_PARASITES', 'endoparasitosis'),
  ('LIVESTOCK_DISEASE_LSD', 'lsd'),
  ('LIVESTOCK_DISEASE_MASTITIS', 'mastitis'),
  ('LIVESTOCK_DISEASE_PPR', 'ppr'),
  ('LIVESTOCK_DISEASE_SHEEP_GOAT_POX', 'sgp'),
  ('LIVESTOCK_DISEASE_TRYPANOSOMIASIS', 'trypanosomiasis'),
  ('LOAN', 'loan'),
  ('LSTK_CAMEL', 'camel'),
  ('LSTK_CATTLE', 'cattle'),
  ('LSTK_CHICKEN', 'chicken'),
  ('LSTK_DONKEY', 'donkey'),
  ('LSTK_GOAT', 'goat'),
  ('LSTK_HORSE', 'horse'),
  ('LSTK_MULE', 'mule'),
  ('LSTK_SHEEP', 'sheep'),
  ('MACH_COMBINE', 'combine_harvester'),
  ('MACH_ROW_PLANTER', 'planter'),
  ('MACH_THRESHER', 'multi_crop_trasher'),
  ('MACH_TRACTOR', 'tractor'),
  ('MALE', 'Male'),
  ('MARRIED', 'married'),
  ('MEMBER', 'member'),
  ('MIXED', 'mixed_farming'),
  ('NO', 'no'),
  ('OTHER', 'Other'),
  ('OTHER', 'other'),
  ('OTHER_RELATIVE', 'Other'),
  ('OWNER', 'owner'),
  ('PRIMARY', 'primary'),
  ('SAVING', 'saving'),
  ('SECONDARY', 'secondary'),
  ('SECRETARY', 'secretary'),
  ('SELF', 'Head'),
  ('SIDAAMU_AFOO', 'Sidamo'),
  ('SILTE', 'Silte'),
  ('SINGLE', 'single'),
  ('SOI_CROP_PRODUCTION', 'crop'),
  ('SOI_GOVERNMENT_NGO_SUPPORT', 'gov_ngo'),
  ('SOI_LIVESTOCK_PRODUCTION', 'livestock'),
  ('SOI_OTHERS', 'other'),
  ('SOMALI', 'Somali'),
  ('TENANT', 'tenant'),
  ('TIGRINYA', 'Tigrinya'),
  ('WIDOWED', 'widowed'),
  ('WOLAYTTA', 'Wolaytta'),
  ('WS_IRRIGATION_GROUND', 'irrigation_ground'),
  ('WS_IRRIGATION_SURFACE', 'irrigation_surface'),
  ('WS_RAINFED', 'rainfall'),
  ('WS_SURFACE_WATER', 'surface_water'),
  ('WS_WATER_HARVESTING', 'water_harvesting'),
  ('WS_WELL_GROUND', 'well_water'),
  ('YES', 'yes')
ON CONFLICT DO NOTHING;

-- Codes the pack removed whose new code depends on the member's gender
-- (codelists.py BY_GENDER): Spouse and Child are Wife - Head / Husband - Head and
-- Son / Daughter. A member with no gender keeps the old code.
CREATE TEMP TABLE codelist_by_gender (list_id text, old_code text, gender text, new_code text, PRIMARY KEY (list_id, old_code, gender));
INSERT INTO codelist_by_gender (list_id, old_code, gender, new_code) VALUES
  ('RELATIONSHIP_TO_HEAD', 'SPOUSE', 'Male', 'Husband - Head'),
  ('RELATIONSHIP_TO_HEAD', 'SPOUSE', 'Female', 'Wife - Head'),
  ('RELATIONSHIP_TO_HEAD', 'CHILD', 'Male', 'Son'),
  ('RELATIONSHIP_TO_HEAD', 'CHILD', 'Female', 'Daughter')
ON CONFLICT DO NOTHING;

-- A text value can hold several codes joined by commas (Crop Sown's infestation type
-- "INFT_PEST,INFESTATION_TYPE_CLIMATE", a file import's multi-pick): each code is moved on
-- its own and the value is joined again (without spaces). A value with no old code is
-- returned unchanged.
CREATE FUNCTION pg_temp.codelist_recode_text(p_list text, p_value text) RETURNS text LANGUAGE sql STABLE AS $codelist_recode_text$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM unnest(string_to_array(p_value, ',')) AS e(code)
                             JOIN codelist_renamed r ON r.list_id = p_list AND r.old_code = btrim(e.code))
         THEN (SELECT string_agg(COALESCE(r.new_code, btrim(a.code)), ',' ORDER BY a.n)
                 FROM unnest(string_to_array(p_value, ',')) WITH ORDINALITY AS a(code, n)
                 LEFT JOIN codelist_renamed r ON r.list_id = p_list AND r.old_code = btrim(a.code))
         ELSE p_value END
$codelist_recode_text$;

-- 1. Stored rows.
DO $codelist_rows$
DECLARE
  stored record;
  prefix text;
  target text;
  kind text;
  moved bigint;
BEGIN
  FOR stored IN SELECT * FROM codelist_stored LOOP
    FOREACH prefix IN ARRAY ARRAY['g2p_register_', 'g2p_register_history_', 'g2p_intake_form_'] LOOP
      target := prefix || stored.register;
      SELECT data_type INTO kind FROM information_schema.columns
       WHERE table_schema = 'public' AND table_name = target AND column_name = stored.column_name;
      CONTINUE WHEN kind IS NULL;
      IF kind IN ('json', 'jsonb') THEN
        EXECUTE format(
          'UPDATE public.%1$I SET %2$I = (
             SELECT json_agg(COALESCE(r.new_code, a.code) ORDER BY a.n)
               FROM json_array_elements_text(%2$I::json) WITH ORDINALITY AS a(code, n)
               LEFT JOIN codelist_renamed r ON r.list_id = $1 AND r.old_code = a.code)::%3$s
           WHERE json_typeof(%2$I::json) = ''array''
             AND EXISTS (SELECT 1 FROM json_array_elements_text(%2$I::json) AS e(code)
                         JOIN codelist_renamed r ON r.list_id = $1 AND r.old_code = e.code)',
          target, stored.column_name, kind) USING stored.list_id;
        GET DIAGNOSTICS moved = ROW_COUNT;
        IF moved > 0 THEN
          RAISE NOTICE 'Master Data codes: % rows of %.% moved to the new codes', moved, target, stored.column_name;
        END IF;
        -- A json column can also hold one code as a plain JSON string (rows written
        -- before the column became a list): recode that shape too.
        EXECUTE format(
          'UPDATE public.%1$I t SET %2$I = to_json(pg_temp.codelist_recode_text($1, t.%2$I::json #>> ''{}''))::%3$s
            WHERE json_typeof(t.%2$I::json) = ''string''
              AND pg_temp.codelist_recode_text($1, t.%2$I::json #>> ''{}'') IS DISTINCT FROM t.%2$I::json #>> ''{}''',
          target, stored.column_name, kind) USING stored.list_id;
      ELSE
        EXECUTE format(
          'UPDATE public.%1$I t SET %2$I = pg_temp.codelist_recode_text($1, t.%2$I)
            WHERE pg_temp.codelist_recode_text($1, t.%2$I) IS DISTINCT FROM t.%2$I',
          target, stored.column_name) USING stored.list_id;
      END IF;
      GET DIAGNOSTICS moved = ROW_COUNT;
      IF moved > 0 THEN
        RAISE NOTICE 'Master Data codes: % rows of %.% moved to the new codes', moved, target, stored.column_name;
      END IF;
    END LOOP;
  END LOOP;
END $codelist_rows$;

-- 1b. Household members' relationship by gender (after step 1, so gender is
-- already Male / Female).
DO $codelist_by_gender$
DECLARE
  prefix text;
  target text;
  moved bigint;
BEGIN
  FOREACH prefix IN ARRAY ARRAY['g2p_register_', 'g2p_register_history_', 'g2p_intake_form_'] LOOP
    target := prefix || 'household_members';
    CONTINUE WHEN (SELECT count(*) FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = target
                      AND column_name IN ('relationship_to_the_head', 'gender')) < 2;
    EXECUTE format(
      'UPDATE public.%1$I t SET relationship_to_the_head = g.new_code FROM codelist_by_gender g
        WHERE g.list_id = ''RELATIONSHIP_TO_HEAD'' AND t.relationship_to_the_head = g.old_code
          AND upper(trim(t.gender)) = upper(g.gender)', target);
    GET DIAGNOSTICS moved = ROW_COUNT;
    IF moved > 0 THEN
      RAISE NOTICE 'Master Data codes: % rows of %.relationship_to_the_head moved by gender', moved, target;
    END IF;
  END LOOP;
END $codelist_by_gender$;

-- 2. Change request payloads: a coded field is recoded wherever it sits.
CREATE FUNCTION pg_temp.codelist_recode(payload jsonb) RETURNS jsonb LANGUAGE plpgsql AS $codelist_recode$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(payload) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.codelist_recode(e) ORDER BY n), '[]'::jsonb) INTO result
      FROM jsonb_array_elements(payload) WITH ORDINALITY AS a(e, n);
    RETURN result;
  END IF;
  IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN
    RETURN payload;
  END IF;
  SELECT COALESCE(jsonb_object_agg(kv.key, CASE
           WHEN s.list_id IS NULL THEN pg_temp.codelist_recode(kv.value)
           WHEN jsonb_typeof(kv.value) = 'string' THEN to_jsonb(pg_temp.codelist_recode_text(s.list_id, kv.value #>> '{}'))
           WHEN jsonb_typeof(kv.value) = 'array' THEN (
             SELECT COALESCE(jsonb_agg(CASE WHEN jsonb_typeof(e) = 'string' THEN to_jsonb(COALESCE(
                      (SELECT r.new_code FROM codelist_renamed r WHERE r.list_id = s.list_id AND r.old_code = e #>> '{}'),
                      e #>> '{}')) ELSE e END ORDER BY n), '[]'::jsonb)
               FROM jsonb_array_elements(kv.value) WITH ORDINALITY AS a(e, n))
           ELSE kv.value END), '{}'::jsonb) INTO result
    FROM jsonb_each(payload) AS kv
    LEFT JOIN (SELECT DISTINCT column_name, list_id FROM codelist_stored) s ON s.column_name = kv.key;
  -- A household member's Spouse or Child becomes the code for their gender.
  IF jsonb_typeof(result -> 'relationship_to_the_head') = 'string' THEN
    result := result || COALESCE((
      SELECT jsonb_build_object('relationship_to_the_head', g.new_code) FROM codelist_by_gender g
       WHERE g.list_id = 'RELATIONSHIP_TO_HEAD' AND g.old_code = result ->> 'relationship_to_the_head'
         AND upper(trim(result ->> 'gender')) = upper(g.gender)), '{}'::jsonb);
  END IF;
  RETURN result;
END $codelist_recode$;

DO $codelist_payloads$
DECLARE
  moved bigint;
BEGIN
  IF to_regclass('public.g2p_register_change_request_payloads') IS NULL THEN
    RETURN;
  END IF;
  UPDATE public.g2p_register_change_request_payloads
     SET change_payload = pg_temp.codelist_recode(change_payload::jsonb)::json
   WHERE change_payload IS NOT NULL
     AND change_payload::jsonb IS DISTINCT FROM pg_temp.codelist_recode(change_payload::jsonb);
  GET DIAGNOSTICS moved = ROW_COUNT;
  IF moved > 0 THEN
    RAISE NOTICE 'Master Data codes: % change request payloads moved to the new codes', moved;
  END IF;
END $codelist_payloads$;

-- 3. Display text for the new codes.
UPDATE "public"."registry_languages" l
   SET "domain_translation" = (l."domain_translation"::jsonb || add.text)::json
  FROM (SELECT g."language_id", jsonb_object_agg(c.new_code, g."domain_translation"::jsonb -> c.old_code) AS text
          FROM "public"."registry_languages" g
          JOIN codelist_labels c ON g."domain_translation"::jsonb ? c.old_code
                                AND NOT g."domain_translation"::jsonb ? c.new_code
         GROUP BY g."language_id") add
 WHERE l."language_id" = add."language_id";

UPDATE "public"."registry_languages" l
   SET "core_translation" = (l."core_translation"::jsonb || add.text)::json
  FROM (SELECT g."language_id", jsonb_object_agg(c.new_code, g."core_translation"::jsonb -> c.old_code) AS text
          FROM "public"."registry_languages" g
          JOIN codelist_labels c ON g."core_translation"::jsonb ? c.old_code
                                AND NOT g."core_translation"::jsonb ? c.new_code
         GROUP BY g."language_id") add
 WHERE l."language_id" = add."language_id";

-- The temporary tables and function go with this file, so a replay in the same
-- session (or a later file) starts clean.
DROP FUNCTION pg_temp.codelist_recode(jsonb);
DROP FUNCTION pg_temp.codelist_recode_text(text, text);
DROP TABLE codelist_renamed, codelist_stored, codelist_labels, codelist_by_gender;
