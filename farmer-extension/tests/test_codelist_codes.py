"""The Master Data codes the registry stores follow the ETH-OAN pack (register_domain/codelists.py).

- the stored-data migration (data_migrations/87_zz_codelist_codes.sql) moves exactly
  the codes and columns codelists.py names;
- the server keeps no copy of a Master Data list: every coded field is checked against the Master
  Data list its form widget offers (services/coded_values.py), so the two cannot drift apart.

The modules have no framework imports, so these run without the registry installed.
"""

import importlib.util
import re
from pathlib import Path

import pytest

_EXT = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
_REPO = Path(__file__).parents[2]
_SQL = _EXT / "data_migrations/87_zz_codelist_codes.sql"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


codelists = _load("codelists", _EXT / "register_domain/codelists.py")


def _values(table):
    """The rows the migration inserts into one of its temp tables."""
    sql = _SQL.read_text(encoding="utf-8")
    block = re.search(rf"INSERT INTO {table} \([^)]*\) VALUES\n(.*?)\nON CONFLICT DO NOTHING;", sql, re.S).group(1)
    return [tuple(v.replace("''", "'") for v in re.findall(r"'((?:[^']|'')*)'", row))
            for row in block.splitlines() if row.strip()]


def test_the_migration_moves_the_codes_codelists_names():
    used = {list_id for list_id, _ in codelists.STORED.values()}
    expected = [(list_id, old, new) for list_id in sorted(used) for old, new in codelists.RENAMED[list_id].items()]
    assert _values("codelist_renamed") == expected


def test_the_migration_moves_the_columns_codelists_names():
    expected = [(column, list_id, register) for column, (list_id, registers) in codelists.STORED.items()
                for register in registers]
    assert _values("codelist_stored") == expected


def test_the_migration_moves_spouse_and_child_by_gender_as_codelists_names():
    expected = [(list_id, old, gender, new) for list_id, olds in codelists.BY_GENDER.items()
                for old, genders in olds.items() for gender, new in genders.items()]
    assert _values("codelist_by_gender") == expected


def test_spouse_and_child_read_as_the_code_for_the_gender():
    assert codelists.current("RELATIONSHIP_TO_HEAD", "SPOUSE", "FEMALE") == "Wife - Head"
    assert codelists.current("RELATIONSHIP_TO_HEAD", "CHILD", "m") == "Son"
    assert codelists.current("RELATIONSHIP_TO_HEAD", "CHILD", None) == "CHILD"
    assert codelists.current("RELATIONSHIP_TO_HEAD", "OTHER_RELATIVE") == "Other"


def test_the_migration_gives_every_new_code_the_text_of_its_old_code():
    expected = sorted({(old, new) for renamed in codelists.RENAMED.values() for old, new in renamed.items()})
    assert _values("codelist_labels") == expected


coded_values = _load("coded_values", _EXT / "register_domain/services/coded_values.py")


def _form_lists(field):
    """The Master Data lists the form's widgets offer for a field (section and schema metadata)."""
    roots = (_EXT / "meta_data", _REPO / "register-metadata")
    sql = "\n".join(p.read_text(encoding="utf-8") for root in roots for p in sorted(root.glob("**/*.sql")))
    near = "".join(re.findall(rf'"{field}"[^}}]{{0,400}}', sql))
    return set(re.findall(r'"attribute_id":\s*"([A-Z_]+)"', near))


CHECKED = [(register, field, choice[0]) for register, fields in coded_values.CHOICES_BY_REGISTER.items()
           for field, choice in fields.items()]
# A field the form asks as other questions: the farmer's language, as the mother tongue and the local language.
ASKED_AS = {"language_spoken": ("mother_tongue", "local_language")}


@pytest.mark.parametrize(("register", "field", "list_id"), CHECKED)
def test_a_coded_field_is_checked_against_the_list_its_widget_offers(register, field, list_id):
    for asked in ASKED_AS.get(field, (field,)):
        assert _form_lists(asked) == {list_id}


def test_the_server_keeps_no_copy_of_a_master_data_list():
    assert not (_EXT / "register_domain/models/enums.py").exists()
    for path in _EXT.glob("**/*.py"):
        defined = re.findall(r"^class (\w+)\((?:Str)?Enum\)", path.read_text(encoding="utf-8"), re.M)
        assert not defined, f"{path.name} copies a code list: {defined}"


def test_current_reads_a_replaced_code_as_its_new_code():
    assert codelists.current("EDUCATION_LEVEL", "CAN_READ_AND_WRITE") == "read_write"
    assert codelists.current("EDUCATION_LEVEL", "read_write") == "read_write"
    assert codelists.current("EDUCATION_LEVEL", "PRIMARY") == "PRIMARY"
    assert codelists.current("LANGUAGE", "OTHER") == "Other" and codelists.current("PHONE_NUMBER_TYPE", "OTHER") == "other"
    assert codelists.current("GENDER", None) is None
