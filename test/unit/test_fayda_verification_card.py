"""The farmer record has no Fayda ID verification card.

The seed upserts its placement and the staff API's data migrations run after it,
so the card is off only when the row is not seeded and a migration deletes it
from a database that already has it. Its section definition stays.
"""

from pathlib import Path

EXT = Path(__file__).resolve().parents[2] / "farmer-extension/src/openg2p_registry_farmer_extension"


def test_card_is_not_placed_on_the_farmer_tab():
    rows = (EXT / "meta_data/register-metadata/g2p_register_ui_tab_sections.sql").read_text(encoding="utf-8")
    assert "'farmer_identity_verification'" not in rows


def test_a_data_migration_removes_the_card():
    removed = [path.name for path in (EXT / "data_migrations").glob("*.sql")
               for statement in path.read_text(encoding="utf-8").split(";")
               if "DELETE FROM" in statement and "ui_tab_sections" in statement
               and "'farmer_farmer_tab__farmer_identity_verification'" in statement]
    assert removed
