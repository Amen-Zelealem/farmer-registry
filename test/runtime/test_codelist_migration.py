"""Run the Master Data code migration against an explicitly named disposable database.

python test/runtime/test_codelist_migration.py
Requires psycopg2 and PG* pointing to a database named oan_seed_test_*.

meta_data/site-configuration/87_zz_codelist_codes.sql moves stored codes to the ETH-OAN pack's
codes. This checks every shape a coded column holds (a text column, a JSON list and a JSON
string from before the column became a list, and codes joined by commas), the change request payloads and the display
text, and that a second run (the seed replays it on every deploy) changes nothing.
"""
import json
import os
import unittest
from pathlib import Path

import psycopg2

SQL = (Path(__file__).resolve().parents[2] / "farmer-extension/src/openg2p_registry_farmer_extension"
       / "meta_data/site-configuration/87_zz_codelist_codes.sql")

SCHEMA = """
CREATE TABLE g2p_register_farmers (id int PRIMARY KEY, gender text, income_sources json, source_of_income text, search_text text);
CREATE TABLE g2p_intake_form_farmers (id int PRIMARY KEY, gender text, income_sources jsonb, search_text text);
CREATE TABLE g2p_register_change_request_payloads (id int PRIMARY KEY, change_payload json);
CREATE TABLE registry_languages (language_id int PRIMARY KEY, domain_translation json, core_translation json);
CREATE TABLE g2p_register_household_members (id int PRIMARY KEY, gender text, relationship_to_the_head text, search_text text);
-- Raw inserts write search_text, as test/unit/test_search_text.py asks of every raw register insert.
INSERT INTO g2p_register_farmers (id, gender, income_sources, source_of_income, search_text) VALUES
  (1, 'MALE', '["SOI_GOVERNMENT_NGO_SUPPORT", "crop"]', 'SOI_CROP_PRODUCTION', 'farmer one'),
  (2, 'Female', '"SOI_OTHERS,SOI_CROP_PRODUCTION"', 'SOI_OTHERS, shop', 'farmer two'),
  (3, 'OTHER', 'null', 'crop,shop', 'farmer three');
INSERT INTO g2p_intake_form_farmers (id, gender, income_sources, search_text) VALUES (1, 'FEMALE', '"SOI_OTHERS"', 'farmer one');
INSERT INTO g2p_register_change_request_payloads VALUES
  (1, '[{"gender": "MALE", "income_sources": ["SOI_OTHERS"], "note": "MALE"}]');
INSERT INTO g2p_register_household_members (id, gender, relationship_to_the_head, search_text) VALUES
  (1, 'FEMALE', 'SPOUSE', 'member one'), (2, 'Male', 'CHILD', 'member two'), (3, NULL, 'CHILD', 'member three'),
  (4, 'Male', 'OTHER_RELATIVE', 'member four'), (5, 'Female', 'PARENT', 'member five');
INSERT INTO g2p_register_change_request_payloads VALUES
  (2, '[{"gender": "Male", "relationship_to_the_head": "SPOUSE"}]'),
  (3, '[{"source_of_income": "SOI_OTHERS,shop"}]');
INSERT INTO registry_languages VALUES (1, '{"MALE": "Male", "Female": "Female (kept)", "FEMALE": "Female"}', '{}');
"""


class CodelistMigration(unittest.TestCase):
    def setUp(self):
        if not os.environ.get("PGDATABASE", "").startswith("oan_seed_test_"):
            raise RuntimeError("Disposable seed test database required (PGDATABASE=oan_seed_test_*)")
        self.conn = psycopg2.connect("")
        self.conn.autocommit = True
        self.addCleanup(self.conn.close)
        with self.conn.cursor() as cur:
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            cur.execute(SCHEMA)

    def run_migration(self):
        with self.conn.cursor() as cur:
            cur.execute("BEGIN")
            cur.execute(SQL.read_text(encoding="utf-8"))
            cur.execute("COMMIT")

    def rows(self, sql):
        with self.conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()

    def snapshot(self):
        return (self.rows("SELECT id, gender, income_sources::text FROM g2p_register_farmers ORDER BY id"),
                self.rows("SELECT id, gender, income_sources::text FROM g2p_intake_form_farmers ORDER BY id"),
                self.rows("SELECT change_payload::text FROM g2p_register_change_request_payloads ORDER BY id"),
                self.rows("SELECT domain_translation::text FROM registry_languages"),
                self.rows("SELECT id, relationship_to_the_head FROM g2p_register_household_members ORDER BY id"),
                self.rows("SELECT id, source_of_income FROM g2p_register_farmers ORDER BY id"))

    def test_every_shape_moves_and_a_replay_changes_nothing(self):
        self.run_migration()
        farmers = {i: (g, json.loads(s)) for i, g, s in self.snapshot()[0]}
        self.assertEqual(farmers[1], ("Male", ["gov_ngo", "crop"]))      # text column and JSON list
        self.assertEqual(farmers[2], ("Female", "other,crop"))          # JSON string, codes joined by commas
        self.assertEqual(farmers[3], ("OTHER", None))                   # not an old code: untouched
        intake = self.snapshot()[1]
        self.assertEqual((intake[0][1], json.loads(intake[0][2])), ("Female", "other"))  # jsonb string
        payload = json.loads(dict(self.rows("SELECT id, change_payload::text FROM g2p_register_change_request_payloads"))[1])[0]
        self.assertEqual((payload["gender"], payload["income_sources"], payload["note"]),
                         ("Male", ["other"], "MALE"))                   # only coded fields move
        labels = json.loads(self.snapshot()[3][0][0])
        self.assertEqual((labels["Male"], labels["Female"]), ("Male", "Female (kept)"))
        # Spouse and Child by the member's gender; no gender keeps the old code.
        self.assertEqual(self.snapshot()[4], [(1, "Wife - Head"), (2, "Son"), (3, "CHILD"), (4, "Other"), (5, "PARENT")])
        spouse = json.loads(dict(self.rows("SELECT id, change_payload::text FROM g2p_register_change_request_payloads"))[2])[0]
        self.assertEqual(spouse["relationship_to_the_head"], "Husband - Head")
        # A text value holding codes joined by commas: each code moves, the rest is kept.
        self.assertEqual(self.snapshot()[5], [(1, "crop"), (2, "other,shop"), (3, "crop,shop")])
        joined = json.loads(dict(self.rows("SELECT id, change_payload::text FROM g2p_register_change_request_payloads"))[3])[0]
        self.assertEqual(joined["source_of_income"], "other,shop")
        before = self.snapshot()
        self.run_migration()
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
