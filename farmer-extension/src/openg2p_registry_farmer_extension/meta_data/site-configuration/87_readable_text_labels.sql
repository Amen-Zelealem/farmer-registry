-- Readable text, fourth pass: the labels the deploy 126 re-check still found
-- unclear. Display text only; no id, code, path or validation changes. Each
-- wording follows what the field holds (see the comment on each key). A merge
-- of named translation keys plus one explicit-id UPDATE, so it is idempotent.
-- It sorts after 87_readable_remaining_text.sql and wins over 80 and 86;
-- 88_readable_text_checks.sql fails the seed if one of these reads the old way.

UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "other_land_owner": "Another land owner in the household",
 "required_household_fields": "Household size, male/female counts and another land owner in the household are required",
 "enumerator_accuracy": "Enumerator GPS accuracy (metres)",
 "enumerator_altitude": "Enumerator altitude (metres)",
 "farmer_document": "Farmer or cooperative membership document",
 "total_land_crop_sharing_area": "Crop-sharing or other land (ha)",
 "Intake Form": "Intake form",
 "skipped": "Not needed (decided by another approver)",
 "BASIC": "Basic education",
 "INTERMEDIARY": "Intermediate (middle school)",
 "CROP_SHARE": "Sharecropper",
 "SELF": "Head of household"
}'::jsonb)::json
WHERE "language_code" = 'en';

-- other_land_owner: Yes/No, whether anyone else in the household owns land.
-- enumerator_accuracy: the GPS accuracy, in metres, of the enumerator's position.
-- farmer_document: the document that shows a person is a farmer or a member of a
--   farmer organisation (the FARMER_DOCUMENT_TYPE list).
-- total_land_crop_sharing_area: the land that is neither owned nor rented (the
--   land roll-up counts every parcel that is not OWNER or TENANT here), so the
--   label says "or other land".
-- "Intake Form": the record history's source column prints this stored value.
-- BASIC, INTERMEDIARY, CROP_SHARE, SELF: the codes the register tables and cards print
--   (87_zz_codelist_codes.sql copies these texts to the pack's new codes basic,
--   intermediary and Head),
--   worded as the ETH-OAN pack's display text (openg2p-data #7). BASIC is only the
--   education level in this registry (nothing here renders MOBILE_PHONE_TYPE), so
--   the shared code key is safe.
-- skipped: a task decided by another approver, so this one is not needed.

-- The navigation entry and breadcrumb for the score register.
UPDATE "public"."g2p_register_definitions" SET "register_subject" = 'Household scores'
WHERE "register_id" = 'a1a4d25a-1cd4-4356-abac-638239923092';

-- The household member list's relationship filter carries literal option text.
UPDATE "public"."g2p_register_schemas"
SET "filter_schema" = replace("filter_schema"::jsonb::text, '"label": "Self"', '"label": "Head of household"')::json
WHERE "register_id" = '52979fdd-220c-48dd-8de0-0a434e786427';
