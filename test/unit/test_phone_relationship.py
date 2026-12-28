"""Phone ownership is a web row-window answer, not a server ingestion requirement."""

import ast
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
sys.path.insert(0, str(ROOT / "farmer-extension/tests"))
import definitions  # noqa: E402

PHONE = "c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f"


def _widget_rules():
    path = EXT / "register_domain/services/widget_rules.py"
    spec = importlib.util.spec_from_file_location("phone_widget_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_phone_ownership_is_required_by_the_row_window_but_not_widget_rules():
    section = definitions.section("farmer_phones")
    table = next(w for w in definitions.widgets(section["section_ui_schema"]) if w.get("widget-id") == "phones_table")
    ownership = next(c for c in table["widget-data-columns"] if c["column-key"] == "is_own_phone")
    assert ownership["widget-required"] is False
    assert ownership["widget-data-options"]["actions"] == [{
        "action": "require",
        "condition": {"field": "is_own_phone", "operator": "notEquals", "value": "__required__"},
    }]

    rules = _widget_rules().collect_rules([(PHONE, section["section_ui_schema"])])[PHONE]
    assert "is_own_phone" not in rules or rules["is_own_phone"].get("required") is not True
    # ODK, file import, Pula, copied farmers and an earlier row can omit this answer;
    # check_record accepts each source because number and type are the server requirements.
    for source, internal_id in (("ODK", ""), ("import", ""), ("earlier", "old-phone")):
        row = {"phone_type": "other", "phone_number": "0912345678", "internal_record_id": internal_id}
        assert _widget_rules().check_record(row, rules) == [], source

    migration_path = EXT / "register_domain/services/migration_form.py"
    migration_spec = importlib.util.spec_from_file_location("phone_migration_form", migration_path)
    migration = importlib.util.module_from_spec(migration_spec)
    migration_spec.loader.exec_module(migration)
    optional = migration.for_form(migration.MIGRATION_FORM_ID, section["section_ui_schema"])
    optional_table = next(w for w in definitions.widgets(optional) if w.get("widget-id") == "phones_table")
    optional_ownership = next(c for c in optional_table["widget-data-columns"] if c["column-key"] == "is_own_phone")
    assert optional_ownership["widget-required"] is False
    assert not optional_ownership.get("widget-data-options", {}).get("actions")


def test_a_farmer_with_only_another_persons_number_derives_no():
    source = (EXT / "register_domain/services/derivations.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "is_own_phone")
    own_types = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == "OWN_PHONE_TYPES" for target in node.targets))
    namespace = {"OWN_PHONE_TYPES": ast.literal_eval(own_types)}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "derivations.py", "exec"), namespace)
    is_own_phone = namespace["is_own_phone"]
    phones = [SimpleNamespace(is_own_phone=None, phone_type="other", phone_number="0912345678")]
    assert any(is_own_phone(phone) for phone in phones) is False
    assert "farmer.has_personal_phone = any(is_own_phone(p) for p in phones)" in source
