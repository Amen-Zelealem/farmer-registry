-- year_of_acquisition (Land, and its history/intake-form twins) moves from a
-- bare year integer to a real date, so the web intake can collect a full
-- acquisition date instead of just a year (register_domain/models/land.py,
-- meta_data/register-metadata/g2p_register_sections.sql).
--
-- Existing rows only ever held a year, never a month or day, so every one is
-- backfilled to January 1st of that year -- lossy by design, there is no real
-- day to recover. ALTER COLUMN ... TYPE has no implicit integer-to-date cast,
-- so it needs a USING expression regardless; this file is the only thing that
-- actually changes the column's type. create_migrate (core) and
-- add_oan_columns (app.py) only ever add a column that is missing, never
-- change one that already exists, so the model/schema type change alone does
-- nothing on any database that already has this column.
--
-- Safe to run again: a table whose column is already `date` is left alone. A
-- table that does not exist yet is skipped.
--
-- The old integer column was never backed by a DB CHECK constraint -- only an
-- app-level widget/validator that governs new submissions, not legacy rows.
-- make_date() errors on a non-positive or out-of-range year (year 0 in
-- particular), so a single bad historical value (bad manual entry, an old
-- bulk import, stale test/seed data) would otherwise abort the ALTER for the
-- whole table. Such values are not real dates anyway, so they are nulled out
-- instead of converted, and counted separately so the loss is auditable.
DO $year_of_acquisition_to_date$
DECLARE
  tbl text;
  current_type text;
  filled bigint;
  invalid bigint;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'g2p_register_lands', 'g2p_register_history_lands', 'g2p_intake_form_lands'
  ] LOOP
    IF to_regclass('public.' || tbl) IS NULL THEN
      CONTINUE;
    END IF;

    SELECT data_type INTO current_type
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = tbl
      AND column_name = 'year_of_acquisition';

    IF current_type IS NULL OR current_type = 'date' THEN
      CONTINUE;
    END IF;

    EXECUTE format(
      'SELECT count(*) FILTER (WHERE year_of_acquisition BETWEEN 1 AND 2050),
              count(*) FILTER (WHERE year_of_acquisition IS NOT NULL
                                 AND year_of_acquisition NOT BETWEEN 1 AND 2050)
       FROM public.%I',
      tbl
    ) INTO filled, invalid;

    EXECUTE format(
      'ALTER TABLE public.%I
         ALTER COLUMN year_of_acquisition TYPE date
         USING CASE
           WHEN year_of_acquisition BETWEEN 1 AND 2050
           THEN make_date(year_of_acquisition, 1, 1)
           ELSE NULL
         END',
      tbl
    );

    RAISE NOTICE
      'year_of_acquisition converted to date on %: % existing value(s) set to January 1st of their year, % invalid value(s) nulled out',
      tbl, filled, invalid;
  END LOOP;
END $year_of_acquisition_to_date$;
