-- OAN's form sections, laid out as rows of columns, the way upstream lays out
-- its own: identity, personal information, socio-economic and health,
-- membership, household information, location and documents.
--
-- form_layout says which widget goes in which column, in what order. A widget
-- with only a "widget-id" (plus any keys to change) is upstream's widget of that
-- id, taken from the upstream section on every run; a widget written out in
-- full is OAN's. 90_checks.sql fails the seed if an upstream id is not found.
-- column_span widens a column: the location map takes two.
--
-- Staff-entered dates use upstream's Ethiopian-calendar input through the
-- date widget's "ethiopian" variant (15_sections.sql). Stored values stay
-- Gregorian ISO dates; server-derived Ethiopian twins still feed reports.
--
-- Yes/no questions are radios with the static options true and false: the
-- platform boolean radio saves "No" as empty, so a required question could not
-- be answered No. An unanswered question stays empty.

-- Documents: six categories, each with the kind of document and up to
-- `slots` files. Only the identity document is required.
--
-- The staff UI saves each file under its file widget's label, and on reload
-- puts a document back at documents.<label>, one file per label. So a category
-- is `slots` upstream file widgets with the labels <category>_1, <category>_2
-- and so on; the first one is shown as OAN's documents widget
-- ("widget-variant": "oan-documents"), which lists the category's files and
-- adds a new one to the first free slot, and the others render nothing
-- ("oan-document-slot"). Upload, storage and reload stay upstream's. The slot
-- labels are keys (translated to plain text, for example "Identity document 1",
-- in 87_readable_remaining_text.sql), so they read back to the same field.
-- The kind of document in each category is a Master Data list of the country
-- pack (ETH-OAN: IDENTITY_DOCUMENT_TYPE, BANK_DOCUMENT_TYPE, LAND_DOCUMENT_TYPE,
-- REPRESENTATIVE_DOCUMENT_TYPE, FARMER_DOCUMENT_TYPE, DOCUMENT_PURPOSE), like
-- every other dropdown: nothing is listed in the registry.
WITH doc_categories (category, col, ord, type_field, required, attribute_id) AS (
  VALUES
  ('identity_document', 1, 1, 'identity_document_type', true, 'IDENTITY_DOCUMENT_TYPE'),
  ('bank_document', 1, 2, 'bank_document_type', false, 'BANK_DOCUMENT_TYPE'),
  ('land_document', 2, 1, 'land_document_type', false, 'LAND_DOCUMENT_TYPE'),
  ('representative_document', 2, 2, 'representative_document_type', false, 'REPRESENTATIVE_DOCUMENT_TYPE'),
  ('farmer_document', 3, 1, 'farmer_document_type', false, 'FARMER_DOCUMENT_TYPE'),
  ('other_document', 3, 2, 'other_document_purpose', false, 'DOCUMENT_PURPOSE')
),
doc_settings (slots, accept, max_size) AS (
  VALUES (5, '.pdf,.jpg,.jpeg,.png', 2097152)
),
doc_widgets (col, ord, w) AS (
  -- The kind of document: the category's Master Data list.
  SELECT c.col, c.ord * 100, jsonb_build_object(
    'widget', 'select', 'widget-id', c.type_field, 'widget-type', 'input', 'widget-label', c.type_field,
    'widget-readonly', false, 'widget-required', c.required,
    'widget-data-path', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.' || c.type_field,
    'widget-data-source', jsonb_build_object('type', 'api', 'method', 'POST', 'service', 'attributes',
      'endpoint', 'values', 'labelKey', 'value_display', 'valueKey', 'value_code',
      'params', jsonb_build_object('attribute_id', c.attribute_id)))
  FROM doc_categories c
  UNION ALL
  -- "Other" also names the document.
  SELECT c.col, c.ord * 100 + 1, jsonb_build_object(
    'widget', 'text', 'widget-id', 'other_document_name', 'widget-type', 'input', 'widget-label', 'other_document_name',
    'widget-readonly', false, 'widget-required', false,
    'widget-data-path', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_document_name',
    'widget-data-validation', jsonb_build_object('maxLength', 100))
  FROM doc_categories c WHERE c.category = 'other_document'
  UNION ALL
  SELECT c.col, c.ord * 100 + 10 + n, jsonb_build_object(
    'widget', 'file', 'widget-id', c.category || '_' || n, 'widget-type', 'input',
    'widget-label', c.category || '_' || n, 'widget-required', c.required AND n = 1,
    'widget-variant', CASE WHEN n = 1 THEN 'oan-documents' ELSE 'oan-document-slot' END,
    'widget-data-path', 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.documents.' || c.category || '_' || n,
    'widget-data-options', jsonb_build_object('accept', d.accept, 'maxSize', d.max_size)
      || CASE WHEN n = 1 THEN jsonb_build_object(
           'title', c.category,
           'slots', (SELECT jsonb_agg('a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.documents.' || c.category || '_' || k ORDER BY k)
                     FROM generate_series(1, d.slots) k))
         ELSE '{}'::jsonb END)
  FROM doc_categories c CROSS JOIN doc_settings d CROSS JOIN generate_series(1, d.slots) n
),
form_layout (section_id, upstream_section_id, col, ord, w) AS (
  VALUES
  -- Personal information, one section as upstream has it: the farmer's name in
  -- English and in their own language, each as the first, father's and
  -- grandfather's name (upstream's first, middle and last name are the English
  -- ones). Column 1: the English names. Column 2: the language heading the
  -- own-language names (with the typed "Other" languages when there are). Column 3: the names in Amharic. Column 4: gender, the
  -- birth date in both calendars, the age, marital status and education.
  -- The language is upstream's language_spoken; the second,
  -- local-language question is retired.
  -- Fayda fills in the English name, and the own-language name when the language is Amharic or not chosen yet; both are then
  -- locked (the server refuses a change). Names in a Ge'ez-script language
  -- must be in Ge'ez (derived.local_name_problems).
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 1, 1,
   '{"widget-id": "first_name", "widget-label": "first_name_eng",
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}}'::jsonb),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 1, 2,
   '{"widget-id": "middle_name", "widget-label": "fathers_name_eng",
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 1, 3,
   '{"widget-id": "last_name", "widget-label": "grandfathers_name_eng",
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 7,
   '{"widget": "oan-local-name", "widget-id": "local_name", "widget-type": "input", "widget-label": "local_name",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": {"marker": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.local_name_from_fayda"},
     "widget-data-options": {"languagePath": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.language_spoken", "language": "Amharic",
                            "fields": ["a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.first_name_local", "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.middle_name_local", "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_name_local"]}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 1, '{"widget-id": "gender", "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 2,
   -- Upstream disables the birth date once an age is typed; one rule decides
   -- (the last wins), so here it is locked once Fayda verified it instead,
   -- and the server checks the age against the birth date.
   '{"widget-id": "birth_date",
     "widget-data-options": {"maxDate": "today", "minDate": "1900-01-01",
       "action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 3,
   -- The Ethiopian-calendar twin of the birth date, derived on save and shown
   -- only once there is one.
   '{"widget": "text", "widget-id": "birth_date_ec", "widget-type": "input", "widget-label": "birth_date_ec",
     "widget-readonly": true, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.birth_date_ec",
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.birth_date_ec", "operator": "notEmpty"}}]}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 4, '{"widget-id": "estimated_age", "widget-data-format": {"allowSigned": false, "numericType": "integer"}}'),
  -- The age is calculated from the birth date: upstream disables the age once
  -- there is a birth date, and this widget (it renders nothing) fills it in
  -- completed years when the birth date is picked or changed.
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 7,
   '{"widget": "oan-age-from-birth-date", "widget-id": "age_from_birth_date", "widget-type": "input",
     "widget-label": "estimated_age", "widget-readonly": false, "widget-required": false,
     "widget-data-path": {"birthDate": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.birth_date",
                          "age": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.estimated_age"}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 1,
   '{"widget": "select", "widget-id": "language_spoken", "widget-type": "input", "widget-label": "farmers_language",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.language_spoken",
     "widget-data-source": {"type": "api", "method": "POST", "params": {"attribute_id": "LANGUAGE"},
                            "service": "attributes", "endpoint": "values", "labelKey": "value_display", "valueKey": "value_code"}}'),
    -- The language typed in ODK when the Local Language or the mother tongue
  -- was "Other"; shown only when filled.
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 2,
   '{"widget": "text", "widget-id": "other_local_language", "widget-type": "input", "widget-label": "other_local_language",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_local_language", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_local_language", "operator": "notEmpty"}}]}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 3,
   '{"widget": "text", "widget-id": "other_language", "widget-type": "input", "widget-label": "other_language",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_language", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_language", "operator": "notEmpty"}}]}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 4,
   '{"widget": "text", "widget-id": "first_name_local", "widget-type": "input", "widget-label": "first_name_local",
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.first_name_local", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.local_name_from_fayda", "operator": "equals", "value": true}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 5,
   '{"widget": "text", "widget-id": "middle_name_local", "widget-type": "input", "widget-label": "fathers_name_local",
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.middle_name_local", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.local_name_from_fayda", "operator": "equals", "value": true}}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 2, 6,
   '{"widget": "text", "widget-id": "last_name_local", "widget-type": "input", "widget-label": "grandfathers_name_local",
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_name_local", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.local_name_from_fayda", "operator": "equals", "value": true}}}'),
  -- The farmer's name in Amharic, whatever their own language, heading the
  -- third column; optional.
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 3, 1,
   '{"widget": "text", "widget-id": "first_name_amharic", "widget-type": "input", "widget-label": "first_name_amharic",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.first_name_amharic", "widget-data-validation": {"maxLength": 100}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 3, 2,
   '{"widget": "text", "widget-id": "father_name_amharic", "widget-type": "input", "widget-label": "father_name_amharic",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.father_name_amharic", "widget-data-validation": {"maxLength": 100}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 3, 3,
   '{"widget": "text", "widget-id": "grandfather_name_amharic", "widget-type": "input", "widget-label": "grandfather_name_amharic",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.grandfather_name_amharic", "widget-data-validation": {"maxLength": 100}}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 5, '{"widget-id": "marital_status"}'),
  ('farmer_personal_details', 'farmer_farmer_personal_identification_section_01', 4, 6, '{"widget-id": "education_level"}'),
  -- Identity, in the order it is filled in: whether the farmer has a national
  -- ID, then (when yes) the Fayda ID, typed by staff (FIN, 12 digits, or FAN,
  -- 16 digits), then the Fayda registration ID; the other systems' IDs in the
  -- next column. Approval is the control: a typed ID with the uploaded ID
  -- document is accepted; verification (18_identity_verification.sql, on the
  -- farmer's record) is evidence, and a verified ID is locked afterwards.
  -- Before all of it, the farmer's consent to their data being collected and
  -- used for the registration, as the ODK form asks first.
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 1, 1,
   '{"widget": "radio", "widget-id": "consent_form", "widget-type": "input", "widget-label": "consent_form",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.consent_form",
     "widget-data-helptext": "consent_form_help",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 1, 2,
   '{"widget": "radio", "widget-id": "has_national_id", "widget-type": "input", "widget-label": "has_national_id",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.has_national_id",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 1, 3,
     '{"widget": "oan-fayda-id", "widget-id": "foundational_id", "widget-type": "input", "widget-label": "fayda_fin",
      "widget-readonly": false, "widget-required": false,
      "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.foundational_id",
     "widget-data-placeholder": "12 or 16 digits",
     "widget-data-helptext": "fayda_id_help",
     "widget-data-validation": {"pattern": "^([0-9]{12}|[0-9]{16})$", "patternMessage": "fayda_fin_format"},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.has_national_id", "operator": "equals", "value": true}}, {"action": "require", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.has_national_id", "operator": "equals", "value": true}}, {"action": "disable", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.last_authentication_status", "operator": "equals", "value": "SUCCESS"}}]}}'),
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 1, 4,
   '{"widget": "text", "widget-id": "rid", "widget-type": "input", "widget-label": "fayda_rid",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.rid",
     "widget-data-validation": {"pattern": "^[0-9]{29}$", "patternMessage": "fayda_rid_format"},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.has_national_id", "operator": "notEmpty"}}, {"action": "require", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.has_national_id", "operator": "equals", "value": false}}]}}'),
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 2, 1,
   '{"widget": "text", "widget-id": "odk_farmer_id", "widget-type": "input", "widget-label": "odk_farmer_id",
     "widget-readonly": true, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.odk_farmer_id", "widget-data-validation": {"maxLength": 64},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.odk_farmer_id", "operator": "notEmpty"}}]}}'),
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 2, 2,
   '{"widget": "text", "widget-id": "pula_id", "widget-type": "input", "widget-label": "pula_id",
     "widget-readonly": true, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.pula_id", "widget-data-validation": {"maxLength": 64},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.pula_id", "operator": "notEmpty"}}]}}'),
  -- The identifier the farmer or household had in an earlier system, entered by
  -- staff or carried over by a migration. Optional and editable.
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 2, 3,
   '{"widget": "text", "widget-id": "legacy_id", "widget-type": "input", "widget-label": "legacy_id",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.legacy_id", "widget-data-validation": {"maxLength": 64}}'),
  -- The PSUT identifier from Gen 1: free text, optional and editable.
  ('farmer_identity', 'farmer_farmer_personal_identification_section_01', 2, 4,
   '{"widget": "text", "widget-id": "psut", "widget-type": "input", "widget-label": "psut",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.psut", "widget-data-validation": {"maxLength": 100}}'),

  -- Socio-economic and health: disability, income, then farming.
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 1, 1,
   '{"widget": "radio", "widget-id": "disabled", "widget-type": "input", "widget-label": "disabled",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.disabled",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 1, 2, '{"widget-id": "disability_type"}'),
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 1, 3, '{"widget-id": "disability_severity"}'),
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 2, 1, '{"widget-id": "source_of_income", "widget-required": true}'),
  -- The other source of income, asked when the source is "Others".
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 2, 2,
   '{"widget": "text", "widget-id": "source_of_income_other", "widget-type": "input", "widget-label": "source_of_income_other",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.source_of_income_other",
     "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"actions": [
       {"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.source_of_income", "value": "other", "operator": "equals"}},
       {"action": "require", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.source_of_income", "value": "other", "operator": "equals"}}]}}'),
  -- Productive Safety Net Programme beneficiary.
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 2, 3,
   '{"widget": "radio", "widget-id": "is_psnp_user", "widget-type": "input", "widget-label": "is_psnp_user",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.is_psnp_user",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 3, 1,
   '{"widget": "radio", "widget-id": "is_farmer", "widget-type": "input", "widget-label": "is_farmer",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.is_farmer",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('farmer_socio_economic_health', 'farmer_farmer_socio_economic_and_health_section_04', 3, 2,
   '{"widget": "select", "widget-id": "farming_type", "widget-type": "input", "widget-label": "farming_type",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.farming_type",
     "widget-data-source": {"type": "api", "method": "POST", "params": {"attribute_id": "FARMING_TYPE"},
                            "service": "attributes", "endpoint": "values", "labelKey": "value_display", "valueKey": "value_code"},
     "widget-data-options": {"actions": [
       {"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.is_farmer", "value": true, "operator": "equals"}}]}}'),

  -- Membership: one column per kind of membership, and the cluster's focal
  -- commodity for cluster members.
  ('farmer_membership', 'farmer_membership_membership_details_01', 1, 1, '{"widget-id": "is_primary_cooperative_member"}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 1, 2,
   -- Required only when the member answer is yes (the name is hidden otherwise).
   '{"widget-id": "primary_cooperative_name", "widget-required": false,
     "widget-data-options": {"actions": [
       {"action": "show", "condition": {"field": "495f251c-83a5-4025-a307-1925712c9d0b.is_primary_cooperative_member", "value": true, "operator": "equals"}},
       {"action": "require", "condition": {"field": "495f251c-83a5-4025-a307-1925712c9d0b.is_primary_cooperative_member", "value": true, "operator": "equals"}}]}}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 2, 1, '{"widget-id": "is_cooperative_union_member"}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 2, 2,
   -- Required only when the member answer is yes (the name is hidden otherwise).
   '{"widget-id": "cooperative_union_name", "widget-required": false,
     "widget-data-options": {"actions": [
       {"action": "show", "condition": {"field": "495f251c-83a5-4025-a307-1925712c9d0b.is_cooperative_union_member", "value": true, "operator": "equals"}},
       {"action": "require", "condition": {"field": "495f251c-83a5-4025-a307-1925712c9d0b.is_cooperative_union_member", "value": true, "operator": "equals"}}]}}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 3, 1, '{"widget-id": "is_farmer_cluster_member"}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 3, 2, '{"widget-id": "farmer_cluster_role", "widget-readonly": false}'),
  ('farmer_membership', 'farmer_membership_membership_details_01', 3, 3,
   '{"widget": "select", "widget-id": "primary_commodity", "widget-type": "input", "widget-label": "primary_commodity",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "495f251c-83a5-4025-a307-1925712c9d0b.primary_commodity",
     "widget-data-source": {"type": "api", "method": "POST", "params": {"attribute_id": "CROP_COMMODITY"},
                            "service": "attributes", "endpoint": "values", "labelKey": "value_display", "valueKey": "value_code"},
     "widget-data-options": {"actions": [
       {"action": "show", "condition": {"field": "495f251c-83a5-4025-a307-1925712c9d0b.is_farmer_cluster_member", "value": true, "operator": "equals"}}]}}'),

  -- Household information: its size, its make-up, then who else is in it.
  ('household_information', 'household_household_household_information_section_01', 1, 1, '{"widget-id": "size_of_group"}'),
  ('household_information', 'household_household_household_information_section_01', 1, 2, '{"widget-id": "number_of_children"}'),
  ('household_information', 'household_household_household_information_section_01', 2, 1, '{"widget-id": "number_of_male_members"}'),
  ('household_information', 'household_household_household_information_section_01', 2, 2, '{"widget-id": "number_of_female_members"}'),
  ('household_information', 'household_household_household_information_section_01', 2, 3, '{"widget-id": "number_of_elderly_members"}'),
  ('household_information', 'household_household_household_information_section_01', 3, 1,
   '{"widget": "radio", "widget-id": "other_land_owner", "widget-type": "input", "widget-label": "other_land_owner",
     "widget-readonly": false, "widget-required": true,
     "widget-data-path": "9055ab43-c85d-4833-bd00-ca657bb72644.other_land_owner",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('household_information', 'household_household_household_information_section_01', 3, 2,
   '{"widget": "radio", "widget-id": "other_farmer_in_household", "widget-type": "input", "widget-label": "other_farmer_in_household",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "9055ab43-c85d-4833-bd00-ca657bb72644.other_farmer_in_household",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('household_information', 'household_household_household_information_section_01', 3, 3,
   '{"widget": "radio", "widget-id": "father_included", "widget-type": "input", "widget-label": "father_included",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "9055ab43-c85d-4833-bd00-ca657bb72644.father_included",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('household_information', 'household_household_household_information_section_01', 3, 4,
   '{"widget": "radio", "widget-id": "mother_included", "widget-type": "input", "widget-label": "mother_included",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "9055ab43-c85d-4833-bd00-ca657bb72644.mother_included",
     "widget-data-format": {"layout": "horizontal"},
     "widget-data-source": {"type": "static", "options": [{"label": "YES", "value": true}, {"label": "NO", "value": false}]}}'),
  ('household_information', 'household_household_household_information_section_01', 3, 5,
   '{"widget": "text", "widget-id": "legacy_id", "widget-type": "input", "widget-label": "legacy_id",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "9055ab43-c85d-4833-bd00-ca657bb72644.legacy_id", "widget-data-validation": {"maxLength": 64}}'),

  -- Location: the map across the first two columns, the location and the
  -- address in the third. The map pins where the farmer lives: OpenStreetMap
  -- tiles kept to Ethiopia ("bounds"), click or drag to place the pin, or use
  -- the device's position. The pin fills the location hierarchy from Master
  -- Data, so every OAN registry and dashboard uses the same map and ids: Master
  -- Data serves the woreda polygons it seeds from the country pack (ETH-OAN's
  -- boundaries/, OCHA COD-AB), the woreda under the pin gives its P-code, and
  -- its region and zone are read from Master Data. The kebele has no polygons,
  -- so it is chosen from the woreda's list; where a woreda has no polygon (new
  -- since 2021) the location is chosen from the lists. Latitude and longitude
  -- are the pin's; the altitude is the device's when it reports one, otherwise
  -- the ground elevation at the pin from "elevationUrl". That sends the pin's
  -- coordinates to the elevation service, so remove "elevationUrl" where that
  -- is not acceptable, and the altitude stays as typed. Tile and elevation hosts
  -- must be allowed by the staff UI's CSP (CSP_SRC_IMG, CSP_SRC_CONNECT).
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 1, '{"widget-id": "farmer_geo_hierarchy"}'),
  -- The woreda and kebele the enumerator typed when the ODK form's list did
  -- not have them; filled by the ODK import and shown only when filled (the
  -- Master Data lists have no "Other" to pick, so nothing else shows them).
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 2,
   '{"widget": "text", "widget-id": "other_woreda", "widget-type": "input", "widget-label": "other_woreda",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_woreda", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_woreda", "operator": "notEmpty"}}]}}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 3,
   '{"widget": "text", "widget-id": "other_kebele", "widget-type": "input", "widget-label": "other_kebele",
     "widget-readonly": false, "widget-required": false,
     "widget-data-path": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_kebele", "widget-data-validation": {"maxLength": 100},
     "widget-data-options": {"actions": [{"action": "show", "condition": {"field": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.other_kebele", "operator": "notEmpty"}}]}}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 4, '{"widget-id": "address_line_1"}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 5, '{"widget-id": "address_line_2"}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 6, '{"widget-id": "postal_code"}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 7, '{"widget-id": "country_code", "widget-readonly": true, "widget-data-default": "ET", "widget-data-validation": {"pattern": "^[A-Z]{2}$", "minLength": 2, "maxLength": 2, "patternMessage": "country_code_format"}}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 2, 9, '{"widget-id": "plus_code"}'),
  ('farmer_location', 'farmer_farmer_location_section_03', 1, 1,
   '{"widget": "oan-geo-point", "widget-id": "farmer_geo_point", "widget-type": "input",
     "widget-label": "farmer_map_pin", "widget-readonly": false, "widget-required": false,
     "widget-data-path": {"latitude": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.latitude",
                          "longitude": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.longitude",
                          "altitude": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.altitude",
                          "hierarchy": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.geo_code_hierarchy_json",
                          "location": "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd.geo_lowest_level_value_id"},
     "widget-data-format": {"bounds": [[3.3, 32.9], [15.0, 48.1]], "minZoom": 5,
                            "boundaries": {"url": "/api/master-data/geo-boundary?level=woreda",
                                           "geoSource": {"service": "master-data", "method": "POST",
                                                         "levelsEndpoint": "get-all-g2p-geo-levels",
                                                         "valuesEndpoint": "geo-level-values"}},
                            "tileUrl": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                            "attribution": "\u00a9 OpenStreetMap contributors; boundaries OCHA COD-AB",
                            "center": [9.145, 40.4897], "zoom": 6, "pinZoom": 15, "maxZoom": 19, "height": 420,
                            "elevationUrl": "https://api.open-meteo.com/v1/elevation?latitude={lat}&longitude={lon}"}}')

  -- Documents: upstream's section, with the categories above as its widgets.
  UNION ALL
  SELECT 'farmer_documents', 'bc882922-9008-4902-8f4f-98db0fa8f9ad', col, ord, w FROM doc_widgets
),
column_span (section_id, col, span) AS (
  VALUES ('farmer_location', 1, 2)
),
placed AS (
  SELECT l.section_id, l.col, l.ord,
         COALESCE(jsonb_path_query_first(u.section_ui_schema, '$.**.widgets[*] ? (@."widget-id" == $id)',
                                         jsonb_build_object('id', l.w->>'widget-id')), '{}'::jsonb) || l.w AS w
  FROM form_layout l
  JOIN "public"."g2p_register_sections" u ON u.section_id = l.upstream_section_id
),
columns AS (
  SELECT p.section_id, p.col,
         jsonb_build_object('panel-id', p.section_id || '_col_' || p.col, 'panel-orientation', 'vertical',
                            'widgets', jsonb_agg(p.w ORDER BY p.ord))
         || COALESCE((SELECT jsonb_build_object('panel-column-span', s.span) FROM column_span s
                      WHERE s.section_id = p.section_id AND s.col = p.col), '{}'::jsonb) AS panel
  FROM placed p
  GROUP BY p.section_id, p.col
),
panels AS (
  SELECT section_id,
         jsonb_build_array(jsonb_build_object('panel-id', section_id || '_row', 'panel-orientation', 'horizontal',
                                              'panels', jsonb_agg(panel ORDER BY col))) AS panels
  FROM columns
  GROUP BY section_id
)
INSERT INTO "public"."g2p_register_sections" (
  "register_id", "section_id", "section_register_id", "is_core_section", "section_mnemonic",
  "section_description", "documents_required", "no_of_verifications_required", "is_list",
  "section_weightage", "section_ui_schema", "cr_auto_approve_for_bene_portal",
  "cr_auto_approve_for_agent_portal", "cr_auto_approve_for_staff_portal", "cr_auto_approve_for_partner")
SELECT u.register_id, d.section_id, u.section_register_id, u.is_core_section,
       d.section_id,
       u.section_description, u.documents_required, u.no_of_verifications_required, u.is_list, u.section_weightage,
       jsonb_set(
         jsonb_set(
           jsonb_set(u.section_ui_schema, '{panels}', p.panels),
           '{section-id}', to_jsonb(d.section_id)),
         -- Identity and the merged personal information section are titled by
         -- a label key of their own; the others keep upstream's title.
         '{section-title}', to_jsonb(CASE
           WHEN d.section_id = 'farmer_identity' THEN d.section_id
           WHEN d.section_id = 'farmer_personal_details' THEN 'farmer_personal_information'
           ELSE u.section_ui_schema->>'section-title'
         END)),
       u.cr_auto_approve_for_bene_portal, u.cr_auto_approve_for_agent_portal,
       u.cr_auto_approve_for_staff_portal, u.cr_auto_approve_for_partner
FROM (SELECT DISTINCT section_id, upstream_section_id FROM form_layout) d
JOIN "public"."g2p_register_sections" u ON u.section_id = d.upstream_section_id
JOIN panels p ON p.section_id = d.section_id
ON CONFLICT ("section_id") DO UPDATE SET
  "register_id" = EXCLUDED."register_id", "section_register_id" = EXCLUDED."section_register_id",
  "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
  "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
  "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
  "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema",
  "cr_auto_approve_for_bene_portal" = EXCLUDED."cr_auto_approve_for_bene_portal",
  "cr_auto_approve_for_agent_portal" = EXCLUDED."cr_auto_approve_for_agent_portal",
  "cr_auto_approve_for_staff_portal" = EXCLUDED."cr_auto_approve_for_staff_portal",
  "cr_auto_approve_for_partner" = EXCLUDED."cr_auto_approve_for_partner";
