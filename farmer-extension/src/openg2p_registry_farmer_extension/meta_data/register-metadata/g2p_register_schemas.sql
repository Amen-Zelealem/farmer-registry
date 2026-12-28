-- g2p_register_schemas: the definitions as they are.
-- Edit the rows here. Every seed run upserts them, so an edit reaches existing
-- databases; removing a row also needs its id in data_migrations/22_retired_rows.sql.
INSERT INTO "public"."g2p_register_schemas" ("register_id","deduplicate_schema","search_result_schema","filter_schema") VALUES
('18df8370-3e9a-493f-aa27-fc1b9e05629c','[
 {"weight": 0.5, "field_name": "water_source", "match_type": "fuzzy"},
 {"weight": 0.25, "field_name": "fertilizer_use", "match_type": "exact"},
 {"weight": 0.25, "field_name": "improved_seed_use", "match_type": "exact"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Farm input ID"},
 {"order": 2, "field_name": "fertilizer_use", "display_label": "Fertilizer use"},
 {"order": 3, "field_name": "pesticide_use", "display_label": "Pesticide use"},
 {"order": 4, "field_name": "improved_seed_use", "display_label": "Improved seed use"},
 {"order": 5, "field_name": "water_source", "display_label": "Water source"}
]','[
 {
  "order": 1,
  "field_name": "fertilizer_use",
  "filter_type": "boolean",
  "display_label": "Fertilizer use",
  "allowed_operators": ["eq"]
 },
 {
  "order": 2,
  "field_name": "pesticide_use",
  "filter_type": "boolean",
  "display_label": "Pesticide use",
  "allowed_operators": ["eq"]
 },
 {
  "order": 3,
  "field_name": "water_source",
  "filter_type": "text",
  "display_label": "Water source",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('1ff9326f-0118-4edf-90e7-7768eae38b43',NULL,NULL,NULL),
('37b44544-4203-4215-ab1e-944994f425ea','[
 {"weight": 0.7, "field_name": "poverty_score", "match_type": "exact"},
 {"weight": 0.3, "field_name": "poverty_score_type", "match_type": "fuzzy"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Poverty score ID"},
 {"order": 2, "field_name": "poverty_score", "display_label": "Poverty score"},
 {"order": 3, "field_name": "poverty_score_type", "display_label": "Score type"}
]','[
 {
  "order": 1,
  "field_name": "poverty_score",
  "filter_type": "number",
  "display_label": "Poverty score",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 2,
  "field_name": "poverty_score_type",
  "filter_type": "text",
  "display_label": "Score type",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('493153d5-07ef-4743-8efd-07f4099772b9','[
 {"weight": 0.4, "field_name": "functional_record_id", "match_type": "exact"},
 {"weight": 0.3, "field_name": "address_line_1", "match_type": "fuzzy"},
 {"weight": 0.3, "field_name": "land_ownership_type", "match_type": "fuzzy"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Land ID"},
 {"order": 2, "field_name": "land_ownership_type", "display_label": "Ownership type"},
 {"order": 3, "field_name": "land_size", "display_label": "Land size"},
 {"order": 4, "field_name": "unit", "display_label": "Unit"},
 {"order": 5, "field_name": "address_line_1", "display_label": "Address"}
]','[
 {
  "order": 1,
  "field_name": "land_ownership_type",
  "filter_type": "text",
  "display_label": "Ownership type",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 2,
  "field_name": "unit",
  "filter_type": "text",
  "display_label": "Unit",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 3,
  "field_name": "country_code",
  "filter_type": "text",
  "display_label": "Country",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('495f251c-83a5-4025-a307-1925712c9d0b','[
 {"weight": 0.4, "field_name": "primary_cooperative_name", "match_type": "fuzzy"},
 {"weight": 0.3, "field_name": "cooperative_union_name", "match_type": "fuzzy"},
 {"weight": 0.3, "field_name": "farmer_cluster_role", "match_type": "fuzzy"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Membership ID"},
 {"order": 2, "field_name": "is_primary_cooperative_member", "display_label": "Primary cooperative member"},
 {"order": 3, "field_name": "primary_cooperative_name", "display_label": "Primary cooperative name"},
 {"order": 4, "field_name": "is_farmer_cluster_member", "display_label": "Farmer cluster member"},
 {"order": 5, "field_name": "farmer_cluster_role", "display_label": "Cluster role"}
]','[
 {
  "order": 1,
  "field_name": "is_primary_cooperative_member",
  "filter_type": "boolean",
  "display_label": "Primary cooperative member",
  "allowed_operators": ["eq"]
 },
 {
  "order": 2,
  "field_name": "is_cooperative_union_member",
  "filter_type": "boolean",
  "display_label": "Cooperative union member",
  "allowed_operators": ["eq"]
 },
 {
  "order": 3,
  "field_name": "farmer_cluster_role",
  "filter_type": "text",
  "display_label": "Cluster role",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('4bcb88a3-fc5e-44d2-abc6-e2c68670c5bb','[
 {"weight": 0.4, "field_name": "livestock_type", "match_type": "fuzzy"},
 {"weight": 0.2, "field_name": "breed", "match_type": "fuzzy"},
 {"weight": 0.4, "field_name": "head_count", "match_type": "exact"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Livestock ID"},
 {"order": 2, "field_name": "livestock_type", "display_label": "Livestock type"},
 {"order": 3, "field_name": "breed", "display_label": "Breed"},
 {"order": 4, "field_name": "head_count", "display_label": "Head count"},
 {"order": 5, "field_name": "livestock_system", "display_label": "Livestock system"}
]','[
 {
  "order": 1,
  "field_name": "livestock_type",
  "filter_type": "text",
  "display_label": "Livestock type",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 2,
  "field_name": "head_count",
  "filter_type": "number",
  "display_label": "Head count",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 3,
  "field_name": "livestock_system",
  "filter_type": "text",
  "display_label": "Livestock system",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('52979fdd-220c-48dd-8de0-0a434e786427','[
 {"weight": 0.35, "field_name": "first_name", "match_type": "fuzzy"},
 {"weight": 0.35, "field_name": "last_name", "match_type": "fuzzy"},
 {"weight": 0.3, "field_name": "birth_date", "match_type": "exact"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Member ID"},
 {"order": 2, "field_name": "first_name", "display_label": "First name"},
 {"order": 3, "field_name": "last_name", "display_label": "Last name"},
 {"order": 4, "field_name": "is_head", "display_label": "Head of household"},
 {"order": 5, "field_name": "relationship_to_the_head", "display_label": "Relationship to the head"},
 {"order": 6, "field_name": "is_disabled", "display_label": "Has a disability"},
 {"order": 7, "field_name": "gender", "display_label": "Gender"}
]','[
 {
  "order": 1,
  "field_name": "first_name",
  "filter_type": "text",
  "display_label": "First name",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 2,
  "field_name": "last_name",
  "filter_type": "text",
  "display_label": "Last name",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 3,
  "field_name": "is_head",
  "filter_type": "boolean",
  "display_label": "Head of household",
  "allowed_operators": ["eq"]
 },
 {
  "order": 4,
  "field_name": "relationship_to_the_head",
  "filter_type": "dropdown",
  "display_label": "Relationship to the head",
  "options_source": [
   {"label": "Head of household", "value": "Head"},
   {"label": "Spouse", "value": "SPOUSE"},
   {"label": "Child", "value": "CHILD"},
   {"label": "Parent", "value": "PARENT"},
   {"label": "Sibling", "value": "SIBLING"},
   {"label": "Other relative", "value": "OTHER_RELATIVE"},
   {"label": "Non-relative", "value": "NON_RELATIVE"},
   {"label": "Wife", "value": "Wife - Head"},
   {"label": "Husband", "value": "Husband - Head"},
   {"label": "Son", "value": "Son"},
   {"label": "Daughter", "value": "Daughter"},
   {"label": "Other", "value": "Other"}
  ],
  "allowed_operators": ["eq", "in"]
 },
 {
  "order": 5,
  "field_name": "is_disabled",
  "filter_type": "boolean",
  "display_label": "Has a disability",
  "allowed_operators": ["eq"]
 }
]'),
('5fa096f8-ffdc-4b0a-ab16-9ca386c23310','[
 {"weight": 0.5, "field_name": "commodity", "match_type": "fuzzy"},
 {"weight": 0.3, "field_name": "season", "match_type": "fuzzy"},
 {"weight": 0.2, "field_name": "end_use", "match_type": "fuzzy"}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Crop ID"},
 {"order": 2, "field_name": "commodity", "display_label": "Commodity"},
 {"order": 3, "field_name": "season", "display_label": "Season"},
 {"order": 4, "field_name": "end_use", "display_label": "End use"},
 {"order": 5, "field_name": "planted_date", "display_label": "Planted date"}
]','[
 {
  "order": 1,
  "field_name": "commodity",
  "filter_type": "text",
  "display_label": "Commodity",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 2,
  "field_name": "season",
  "filter_type": "text",
  "display_label": "Season",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 3,
  "field_name": "end_use",
  "filter_type": "text",
  "display_label": "End use",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('9055ab43-c85d-4833-bd00-ca657bb72644','[
 {"weight": 0.8, "field_name": "address_line_1", "match_type": "fuzzy"},
 {"weight": 0.2, "field_name": "size_of_group", "match_type": "exact"}
]','[
 {"order": 1, "field_name": "size_of_group", "display_label": "Household size"},
 {"order": 2, "field_name": "number_of_male_members", "display_label": "Number of male members"},
 {"order": 3, "field_name": "number_of_female_members", "display_label": "Number of female members"},
 {"order": 4, "field_name": "number_of_elderly_members", "display_label": "Number of elderly members"},
 {"order": 5, "field_name": "address_line_1", "display_label": "Address"}
]','[
 {
  "order": 1,
  "field_name": "size_of_group",
  "filter_type": "number_range",
  "display_label": "Household size",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 2,
  "field_name": "number_of_male_members",
  "filter_type": "number_range",
  "display_label": "Number of male members",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 3,
  "field_name": "number_of_female_members",
  "filter_type": "number_range",
  "display_label": "Number of female members",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 4,
  "field_name": "number_of_elderly_members",
  "filter_type": "number_range",
  "display_label": "Number of elderly members",
  "allowed_operators": ["eq", "gt", "lt"]
 },
 {
  "order": 4,
  "field_name": "record_status",
  "filter_type": "dropdown",
  "display_label": "Record status",
  "options_source": [
   {"label": "Active", "value": "ACTIVE"},
   {"label": "Inactive", "value": "INACTIVE"},
   {"label": "Archived", "value": "ARCHIVED"}
  ],
  "allowed_operators": ["eq", "in"]
 }
]'),
('a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','[
 {"weight": 0.3, "field_name": "first_name", "match_type": "fuzzy"},
 {"weight": 0.1, "field_name": "middle_name", "match_type": "fuzzy"},
 {"weight": 0.2, "field_name": "last_name", "match_type": "fuzzy"},
 {"weight": 0.4, "field_name": "birth_date", "match_type": "date_range", "range_days": 7}
]','[
 {"order": 1, "field_name": "functional_record_id", "display_label": "Farmer ID"},
 {"order": 2, "field_name": "first_name", "display_label": "First name"},
 {"order": 3, "field_name": "last_name", "display_label": "Grandfather''s name"},
 {"order": 4, "field_name": "primary_phone_number", "display_label": "Mobile number"},
 {"order": 5, "field_name": "total_land_area", "display_label": "Total land (hectares)"},
 {"order": 6, "field_name": "total_plots", "display_label": "Total plots"},
 {"order": 7, "field_name": "middle_name", "display_label": "Father''s name"},
 {"order": 8, "field_name": "gender", "display_label": "Gender"},
 {"order": 9, "field_name": "birth_date", "display_label": "Birth date"},
 {"order": 10, "field_name": "region_name", "display_label": "Region"},
 {"order": 11, "field_name": "zone_name", "display_label": "Zone"},
 {"order": 12, "field_name": "woreda_name", "display_label": "Woreda"},
 {"order": 13, "field_name": "kebele_name", "display_label": "Kebele"},
 {"order": 14, "field_name": "marital_status", "display_label": "Marital status"},
 {"order": 15, "field_name": "education_level", "display_label": "Education level"},
 {"order": 16, "field_name": "record_status", "display_label": "Status"}
]','[
 {
  "order": 1,
  "field_name": "first_name",
  "filter_type": "text",
  "display_label": "First name",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 2,
  "field_name": "last_name",
  "filter_type": "text",
  "display_label": "Grandfather''s name",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 3,
  "field_name": "gender",
  "filter_type": "dropdown",
  "display_label": "Gender",
  "options_source": [
   {"label": "Male", "value": "Male"},
   {"label": "Female", "value": "Female"},
   {"label": "Other", "value": "OTHERS"},
   {"label": "Unknown", "value": "UNKNOWN"}
  ],
  "allowed_operators": ["eq", "in"]
 },
 {
  "order": 4,
  "field_name": "birth_date",
  "filter_type": "date_range",
  "display_label": "Birth date",
  "allowed_operators": ["eq", "gt", "gte", "lt", "lte", "between"]
 },
 {
  "order": 5,
  "field_name": "region_name",
  "filter_type": "text",
  "display_label": "Region",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 6,
  "field_name": "zone_name",
  "filter_type": "text",
  "display_label": "Zone",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 7,
  "field_name": "woreda_name",
  "filter_type": "text",
  "display_label": "Woreda",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 8,
  "field_name": "kebele_name",
  "filter_type": "text",
  "display_label": "Kebele",
  "allowed_operators": ["eq", "contains"]
 },
 {
  "order": 9,
  "field_name": "registration_date",
  "filter_type": "date_range",
  "display_label": "Registration date",
  "allowed_operators": ["eq", "gt", "gte", "lt", "lte", "between"]
 },
 {
  "order": 10,
  "field_name": "record_status",
  "filter_type": "dropdown",
  "display_label": "Status",
  "options_source": [
   {"label": "Active", "value": "ACTIVE"},
   {"label": "Inactive", "value": "INACTIVE"},
   {"label": "Archived", "value": "ARCHIVED"}
  ],
  "allowed_operators": ["eq", "in"]
 }
]'),
('c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f','[]','[
 {"order": 1, "field_name": "phone_type", "display_label": "Phone type"},
 {"order": 2, "field_name": "phone_number", "display_label": "Phone number"},
 {"order": 3, "field_name": "is_primary", "display_label": "Primary phone number"}
]','[
 {
  "order": 1,
  "field_name": "phone_number",
  "filter_type": "text",
  "display_label": "Phone number",
  "allowed_operators": ["eq", "contains"]
 }
]'),
('c99a5c57-f13f-4c0f-b017-dcae654a71dd',NULL,NULL,NULL),
('dc6161bc-7726-40b9-81f2-ceaf9c4b18c8',NULL,NULL,NULL)
ON CONFLICT ("register_id") DO UPDATE SET "deduplicate_schema" = EXCLUDED."deduplicate_schema", "search_result_schema" = EXCLUDED."search_result_schema", "filter_schema" = EXCLUDED."filter_schema";
