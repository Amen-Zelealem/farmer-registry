"""Check dependencies in the platform seed runner's lexical file order."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402


EXTENSION = (
    Path(__file__).resolve().parents[2]
    / "farmer-extension/src/openg2p_registry_farmer_extension"
)


def test_the_seed_holds_openg2p_folders_only():
    """Rows go in OpenG2P's folders; data changes are data_migrations/, checks ci/validation/seed_checks/."""
    folders = {path.name for path in (EXTENSION / "meta_data").iterdir() if path.is_dir()}
    assert folders == {"awe-integration", "data-models", "data-scopes", "register-metadata", "registry-configurations",
                       "registry-inbound-message-rules", "registry-outbound-messages-templates"}
    assert list((EXTENSION / "data_migrations").glob("*.sql"))
    assert "await run_data_migrations()" in (EXTENSION / "app.py").read_text(encoding="utf-8")


def test_the_normal_and_migration_intake_forms_show_the_same_sections():
    """The migration form is the normal one plus the data migration related fields, minus the Farmer photo
    section (the photo is shown in those fields); both are rows."""
    normal = definitions.attached("a1a4d25a-1cd4-4356-abac-72482721")
    migration = definitions.attached("b447ab26-cef8-4fee-b7d6-b9165c066da3")
    assert "farmer_photo" in normal and "farmer_photo" not in migration
    assert migration == [s for s in normal if s != "farmer_photo"] + ["farmer_data_migration"]
    assert "farmer_data_migration" not in normal


def test_approval_seed_runs_in_dependency_order():
    root = EXTENSION / "awe_meta_data"
    paths = sorted(path.relative_to(root).as_posix() for path in root.rglob("*.sql"))

    assert paths == [
        "10_approval_policy.sql",
        "20_approval_stage.sql",
        "30_approver_rule.sql",
        "50_either_officer_or_admin.sql",
        "60_pula_approver.sql",
        "61_partner_auto_approve.sql",
    ]
    assert (root / "40_callback_secret.sql.tpl").is_file()
