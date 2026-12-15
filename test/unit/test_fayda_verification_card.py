"""The farmer record shows one Fayda verification card.

The seed upserts its placement and the staff API's data migrations run after it,
so the card stays only when the row is seeded and no migration deletes it.
"""

from pathlib import Path

EXT = Path(__file__).resolve().parents[2] / "farmer-extension/src/openg2p_registry_farmer_extension"


def test_card_is_placed_on_the_farmer_tab():
    rows = (EXT / "meta_data/register-metadata/g2p_register_ui_tab_sections.sql").read_text(encoding="utf-8")
    assert "'farmer_farmer_tab','farmer_identity_verification'," in rows


def test_no_data_migration_removes_the_card():
    for path in (EXT / "data_migrations").glob("*.sql"):
        for statement in path.read_text(encoding="utf-8").split(";"):
            if "DELETE FROM" in statement and "ui_tab_sections" in statement:
                assert "'farmer_identity_verification'" not in statement, path.name
