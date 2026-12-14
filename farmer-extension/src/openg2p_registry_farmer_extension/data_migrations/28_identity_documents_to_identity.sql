-- The identity document type and its upload are in the Identity section, as the ODK form asks them
-- (National ID Information). Documents already uploaded were saved under the Documents section; they
-- move with the upload so they stay on the record and the intake form. Safe to run again.
UPDATE "public"."g2p_register_section_documents"
SET "section_id" = 'farmer_identity'
WHERE "section_id" = 'farmer_documents' AND "label" LIKE 'identity\_document\_%';

UPDATE "public"."g2p_intake_section_documents"
SET "section_id" = 'farmer_identity'
WHERE "section_id" = 'farmer_documents' AND "label" LIKE 'identity\_document\_%';
