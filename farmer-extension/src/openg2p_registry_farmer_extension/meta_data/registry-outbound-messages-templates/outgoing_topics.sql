-- The WebSub registration state belongs to the outgestion worker; a re-seed
-- keeps the complete installed topic configuration and worker state. Existing
-- activation/topic settings belong to the environment; do not force-enable a
-- disabled topic or rewrite its registration/checkpoint values during a seed.
INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_registry_farmer_profile_changed_v1_topic','REGISTER','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','dfa42fcf-d9f2-5d75-9c11-41ace99c105e',NULL,'farmer-registry.farmer-profile.changed.v1','Approved farmer changes, for the registries that keep a Farmer reference',TRUE,'2026-11-06 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

-- 3. The answer to Crop's and Livestock's asynchronous search. Crop sends a signed, consented DCI search (POST /dci/async/search);
--    the partner API acknowledges it and publishes the signed answer to the PARTNER topic of the sender's partner
--    id, which the Crop connector receives. A PARTNER topic is not tied to a register or a data model: the answer
--    is built by the same search response template as the synchronous search. The outgestion worker registers the
--    topic at the WebSub hub (PENDING to PROCESSED) without any manual step.
INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_search_response_crop_topic','PARTNER',NULL,NULL,'PARTNER_CROP_SOWN_PARTNER_INTERNAL','farmer-registry.search-response.crop.v1','Async search answers for the Crop registry',TRUE,'2026-12-10 00:00:00','PENDING',0),
('farmer_search_response_livestock_topic','PARTNER',NULL,NULL,'PARTNER_LIVE_STOCK_PARTNER_INTERNAL','farmer-registry.search-response.livestock.v1','Async search answers for the Livestock registry',TRUE,'2026-12-10 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

INSERT INTO "public"."outgoing_topics" ("topic_id","topic_type","register_id","data_model_id","partner_id","websub_topic","description","is_active","created_at","websub_register_status","websub_register_number_of_attempts") VALUES
('farmer_registry_farmer_profile_v1_topic','REGISTER','a1a4d25a-1cd4-4356-abac-985a0b3c6bcd','19e4fc1c-1eb8-5c7a-8ec9-50b7c5bd6cbb',NULL,'farmer-registry.farmer-profile.v1','Approved farmer changes with the farmer profile, for the Crop registry',FALSE,'2026-12-10 00:00:00','PENDING',0)
ON CONFLICT ("topic_id") DO NOTHING;

-- Until Crop and Livestock subscribe to farmer-registry.farmer-profile.changed.v1
-- (their connector definitions, applied by the operator connector-upgrade), the
-- earlier topic farmer_reference_changed_v1_topic (oan.farmer-reference.changed.v1)
-- is kept active, so the registry publishes the notice on both topics. A deploy of
-- the previous seed switched it off, so it is switched back on here; this is the
-- one intended exception to the rule above. It is deactivated again in the change
-- that follows the receivers' switch.
UPDATE "public"."outgoing_topics" SET "is_active" = TRUE
WHERE "topic_id" = 'farmer_reference_changed_v1_topic' AND NOT "is_active";
