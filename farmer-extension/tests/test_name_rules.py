"""The name rule: the pattern the staff UI runs, and the server check.

The pattern is read from the metadata seed, so these tests run the exact string
the widgets carry: in Python's re, and in a browser-style JavaScript RegExp when
node is installed. name_rules.py has no framework imports, so it is loaded by
path:

    uv run --no-project --with pytest python -I -m pytest farmer-extension/tests/test_name_rules.py
"""

import importlib.util
import json
import re
import shutil
import subprocess
import unicodedata
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

_ROOT = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
_spec = importlib.util.spec_from_file_location("name_rules", _ROOT / "register_domain/name_rules.py")
name_rules = importlib.util.module_from_spec(_spec)
sys.modules["name_rules"] = name_rules
_spec.loader.exec_module(name_rules)

def _name_widgets():
    """field -> the validation of each widget and table column showing that name."""
    found = {}
    for row in definitions.rows("g2p_register_sections"):
        for widget in definitions.widgets(row["section_ui_schema"]):
            field = widget.get("column-key") or str(widget.get("widget-data-path", "")).rsplit(".", 1)[-1]
            if field in name_rules.NAME_LABELS and widget.get("widget"):
                found.setdefault(field, []).append(widget.get("widget-data-validation") or {})
    return found


def _pattern(field):
    [pattern] = {validation["pattern"] for validation in _name_widgets()[field]}
    return pattern


# The any-script rule the server applies (the names in the farmer's language, and the cooperative names).
PATTERN = _pattern("first_name_local")
# The English names take what Gen1 form 2.4.6 takes: Latin letters and spaces (^[a-zA-Z\s]*$).
ENGLISH_PATTERN = _pattern("first_name")
ENGLISH_MESSAGE = "Use English letters only (A to Z) and spaces."
ENGLISH_FIELDS = ("first_name", "middle_name", "last_name")
LETTERS_MESSAGE = "Use letters only; spaces, apostrophes and hyphens are allowed."
AMHARIC_MESSAGE = "Use Amharic (Ethiopic script) letters only, with single spaces between words."

ACCEPT = ["Abebe", "አበበ", "O'Neil", "O\u2019Neil", "Mary-Jane", "Abebe Kebede", "José", "Nu\u0301ñez", "a" * 100]
REJECT = ["E2E Test", "Abebe1", "", "  ", "a" * 101, "Abebe_Kebede", "Abebe.", "'-", "Abebe\nKebede", "١٢٣"]

NODE = shutil.which("node")


def python_accepts(text: str) -> bool:
    return re.search(PATTERN, text) is not None


def node_results(texts: list[str], flags: str) -> list[bool]:
    # The pattern and the texts go in on stdin; they are too long for a command line.
    script = (
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const r = new RegExp(input.pattern, input.flags);"
        "console.log(JSON.stringify(input.texts.map(s => r.test(s))));"
    )
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, encoding="utf-8",
                          input=json.dumps({"pattern": PATTERN, "flags": flags, "texts": texts}))
    return json.loads(done.stdout)


def test_the_pattern_has_no_property_escapes():
    assert r"\p{" not in PATTERN
    assert PATTERN.startswith("^") and PATTERN.endswith("$")


@pytest.mark.parametrize("text", ACCEPT)
def test_python_accepts(text):
    assert python_accepts(text)


@pytest.mark.parametrize("text", REJECT)
def test_python_rejects(text):
    assert not python_accepts(text)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("flags", ["", "u"])
def test_javascript_gives_the_same_results(flags):
    texts = ACCEPT + REJECT
    assert node_results(texts, flags) == [python_accepts(t) for t in texts]
    assert node_results(ACCEPT, flags) == [True] * len(ACCEPT)
    assert node_results(REJECT, flags) == [False] * len(REJECT)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_every_character_agrees_between_python_and_javascript():
    texts = [f"a{chr(c)}a" for c in range(0x20, 0x10000) if not 0xD800 <= c <= 0xDFFF]
    expected = [python_accepts(t) for t in texts]
    results = []
    for start in range(0, len(texts), 20000):
        results += node_results(texts[start:start + 20000], "")
    assert results == expected


def test_the_pattern_never_accepts_what_the_server_refuses():
    # Crop's rule is the server check. The pattern may be stricter (it lists the
    # letters of the Unicode version it was written with, so a letter added
    # since is refused in the browser and accepted by the server) but it must
    # not let through what the server then refuses.
    wrong = [hex(c) for c in range(0x20, 0x10000)
             if not 0xD800 <= c <= 0xDFFF and python_accepts(f"a{chr(c)}a") and name_rules.name_issue(f"a{chr(c)}a")]
    assert wrong == []


def test_the_pattern_is_stricter_only_for_letters_newer_than_it():
    newer = [c for c in range(0x20, 0x10000)
             if not 0xD800 <= c <= 0xDFFF and not python_accepts(f"a{chr(c)}a") and name_rules.name_issue(f"a{chr(c)}a") is None]
    assert all(unicodedata.category(chr(c)).startswith(("L", "M")) for c in newer)
    assert len(newer) < 20


@pytest.mark.parametrize("text", ACCEPT)
def test_server_accepts(text):
    assert name_rules.name_issue(text) is None


@pytest.mark.parametrize("text", [t for t in REJECT if t not in ("", "  ")] + [None, 12])
def test_server_rejects(text):
    assert name_rules.name_issue(text)


def test_server_rejects_blank_names_but_the_record_check_leaves_them_to_the_form():
    assert name_rules.name_issue("") == "letters"
    assert name_rules.name_issue("   ") == "letters"
    assert name_rules.name_problems({"first_name": "", "middle_name": "  ", "last_name": None}) == []


def test_message_is_readable():
    assert name_rules.name_problems({"first_name": "E2E Test"}) == [
        "First name (English): use letters only (spaces, apostrophes and hyphens allowed)."]
    assert name_rules.name_problems({"middle_name_local": "Abebe1", "last_name": "Kebede"}) == [
        "Father's name (farmer's language): use letters only (spaces, apostrophes and hyphens allowed)."]
    assert name_rules.name_problems({"last_name": "a" * 101}) == [
        "Grandfather's name (English): too long. Enter at most 100 characters."]
    assert name_rules.name_problems({"first_name": "Abebe", "last_name_local": "ቀበደ"}) == []


def test_every_name_field_is_checked():
    record = dict.fromkeys(name_rules.NAME_LABELS, "X1")
    assert len(name_rules.name_problems(record)) == 9


def test_the_seed_applies_the_rule_to_every_name_field_and_has_its_message():
    widgets = _name_widgets()
    assert set(widgets) == set(name_rules.NAME_LABELS)
    for field, validations in widgets.items():
        message = (AMHARIC_MESSAGE if field.endswith("_amharic") else
                   ENGLISH_MESSAGE if field in ENGLISH_FIELDS else LETTERS_MESSAGE)
        assert {v["patternMessage"] for v in validations} == {message}, field
    checks = (Path(__file__).parents[2] / "ci/validation/seed_checks/90_checks.sql").read_text(encoding="utf-8")
    assert "'Use letters only; spaces, apostrophes and hyphens are allowed.'" in checks


# G2R-625: the names in Amharic take Ethiopic (Ge'ez) letters only, as the ODK form's constraint.
def test_names_in_amharic_take_ethiopic_letters_only():
    assert name_rules.name_problems({"first_name_amharic": "አበበ", "father_name_amharic": "ከበደ ተሰማ",
                                     "grandfather_name_amharic": "ጐበዜ"}) == []
    for value in ("Abebe", "አበበ Abebe", "አበበ1", "አበበ  ከበደ", "አበበ-ከበደ", "O'Neil"):
        assert name_rules.name_problems({"first_name_amharic": value}) == [
            "First name (Amharic): use Amharic (Ethiopic script) letters only, with single spaces between words."], value
    # A combining mark (U+135D-U+135F) follows a letter: alone, first, or as a word by itself it is refused.
    for value in ("\u135d", "\u135d\u135e\u135f", "\u135eአበበ", "አበበ \u135f"):
        assert name_rules.name_problems({"first_name_amharic": value}) == [
            "First name (Amharic): use Amharic (Ethiopic script) letters only, with single spaces between words."], value
    assert name_rules.name_problems({"first_name_amharic": "ገ\u135d", "father_name_amharic": "አበበ ገ\u135f"}) == []
    assert name_rules.name_problems({"grandfather_name_amharic": "ሀ" * 101}) == [
        "Grandfather's name (Amharic): too long. Enter at most 100 characters."]
    # Only the Amharic names: the other names keep the any-script rule.
    assert name_rules.name_problems({"first_name": "Abebe", "first_name_local": "Caaltuu", "last_name_local": "ቀበደ"}) == []


def test_the_form_and_the_odk_form_apply_the_same_amharic_rule():
    import re
    pattern = _pattern("first_name_amharic")
    for value, ok in (("አበበ", True), ("አበበ ከበደ", True), ("Abebe", False), ("አበበ  ከበደ", False), (" አበበ", False),
                      ("ሀ" * 100, True), ("ሀ" * 101, False), ("ገ\u135d", True), ("\u135d", False),
                      ("\u135eአበበ", False), ("አበበ \u135f", False)):
        assert bool(re.match(pattern, value)) is ok, value
        assert (name_rules.name_problems({"first_name_amharic": value}) == []) is ok or value.startswith(" "), value
    checks = (Path(__file__).parents[2] / "ci/validation/seed_checks/90_checks.sql").read_text(encoding="utf-8")
    assert "'Use Amharic (Ethiopic script) letters only, with single spaces between words.'" in checks
    assert "OR E'\\u135D' ~ (w #>> '{widget-data-validation,pattern}')" in checks


@pytest.mark.parametrize("field", ["primary_cooperative_name", "cooperative_union_name"])
def test_cooperative_names_take_letters_only(field):
    """The cooperative and union names carry the same letters-only rule as a person's name."""
    found = []
    for section in definitions.sections().values():
        stack = [section["section_ui_schema"]]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if str(node.get("widget-data-path", "")).endswith("." + field):
                    found.append(node.get("widget-data-validation") or {})
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    assert found and all(v.get("pattern") == PATTERN for v in found)
    assert re.search(PATTERN, "Selam Farmers Cooperative")
    for value in ("563464", "665+6565", ""):
        assert re.search(PATTERN, value) is None


def test_the_english_names_take_latin_letters_and_spaces_only():
    for field in ENGLISH_FIELDS:
        assert {v["pattern"] for v in _name_widgets()[field]} == {ENGLISH_PATTERN}
    for value in ("Abebe", "Abebe Kebede", "ABEBE", "a" * 100):
        assert re.search(ENGLISH_PATTERN, value), value
    for value in ("O'Neil", "O\u2019Neil", "Mary-Jane", "Jos\u00e9", "Nu\u0301\u00f1ez", "\u12a0\u1260\u1260", "Abebe1",
                  "E2E Test", "", "  ", "a" * 101, "Abebe.", "'-"):
        assert not re.search(ENGLISH_PATTERN, value), value
