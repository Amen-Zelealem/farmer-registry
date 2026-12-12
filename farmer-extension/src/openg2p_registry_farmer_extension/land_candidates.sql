-- Read-only view of the lands oan-land-api-integration looks up in NRLAIS: the active lands of
-- the register, then the complete ones (land id, size and unit) of forms still draft or awaiting
-- approval. record_status is ACTIVE for the first, the form's DRAFT or FINAL for the second.
CREATE OR REPLACE VIEW oan_land_enrichment_candidates AS
SELECT l.internal_record_id            AS land_internal_record_id,
       l.link_internal_record_id       AS farmer_internal_record_id,
       btrim(l.land_id)                AS land_id,
       l.record_status,
       l.last_approved_at,
       f.functional_record_id          AS farmer_id,
       f.geo_code_hierarchy_json       AS farmer_geo_code_hierarchy_json,
       l.land_size,
       l.unit,
       l.current_land_use,
       l.shape_type,
       l.shape_coordinates_json,
       l.nrlais_status,
       f.latitude                      AS farmer_latitude,
       f.longitude                     AS farmer_longitude,
       f.is_orphan                     AS farmer_is_orphan
  FROM g2p_register_lands l
  LEFT JOIN g2p_register_farmers f ON f.internal_record_id = l.link_internal_record_id
 WHERE l.record_status = 'ACTIVE'
   AND l.land_id IS NOT NULL
   AND btrim(l.land_id) <> ''
UNION ALL
SELECT l.internal_record_id,
       l.link_internal_record_id,
       btrim(l.land_id),
       s.draft_status,
       NULL::timestamp,
       coalesce(f.functional_record_id, s.application_reference),
       f.geo_code_hierarchy_json,
       l.land_size,
       l.unit,
       l.current_land_use,
       l.shape_type,
       l.shape_coordinates_json,
       l.nrlais_status,
       f.latitude,
       f.longitude,
       f.is_orphan
  FROM g2p_intake_form_lands l
  JOIN g2p_intake_form_submissions s ON s.submission_id = l.submission_id
  LEFT JOIN g2p_intake_form_farmers f ON f.submission_id = l.submission_id
                                     AND f.internal_record_id = l.link_internal_record_id
 WHERE s.approval_status = 'PENDING'
   AND l.record_status = 'ACTIVE'
   AND l.link_internal_record_id IS NOT NULL
   AND btrim(l.land_id) <> ''
   AND l.land_size > 0
   AND btrim(l.unit) <> ''
   AND NOT EXISTS (SELECT 1 FROM g2p_register_lands r WHERE r.internal_record_id = l.internal_record_id);

CREATE INDEX IF NOT EXISTS ix_g2p_register_lands_btrim_land_id
    ON g2p_register_lands (btrim(land_id)) WHERE record_status = 'ACTIVE';

DO $grant$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'oan_land_reader') THEN GRANT SELECT ON oan_land_enrichment_candidates TO oan_land_reader; END IF; END $grant$;
