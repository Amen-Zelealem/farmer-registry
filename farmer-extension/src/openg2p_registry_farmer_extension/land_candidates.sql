-- What oan-land-api-integration reads from the register (plan R3): active lands
-- with a land_id, their current NRLAIS fields, and the farmer's location. The
-- service's sweep and tracker read this view and nothing else, through a
-- read-only login (oan_land_reader) that ops create with its secret; this file
-- only grants to it when it exists, so the registry's own user needs no
-- CREATEROLE. Run at migration, after OAN's columns are added (app.py).
--
-- Kept identical to oan-land-api-integration deploy/sql/oan_land_enrichment_candidates.sql,
-- whose tests apply it to a registry double. Change both together.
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
   AND btrim(l.land_id) <> '';

-- The service looks rows up by land_id; without this every lookup scans the land table.
CREATE INDEX IF NOT EXISTS ix_g2p_register_lands_btrim_land_id
    ON g2p_register_lands (btrim(land_id)) WHERE record_status = 'ACTIVE';

-- One line: the registry runs this file statement by statement, split at ";" + newline.
DO $grant$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'oan_land_reader') THEN GRANT SELECT ON oan_land_enrichment_candidates TO oan_land_reader; END IF; END $grant$;
