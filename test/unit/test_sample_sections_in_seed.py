"""Every section the sample loader saves is on the seeded Farmer intake form.

The loader refuses to start when the form lacks one of its sections, so a section taken off the
form in the metadata seed must also leave the loader. Reads the seed rows and the loader source
only: no database, no platform packages.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOADER = ROOT / "docker/db-seed/load_sample_data.py"
SEED = next((ROOT / "farmer-extension/src").glob("*/meta_data/register-metadata"))
FORM = "farmer_ingestion_intake"


def rows(table):
    """The quoted values of each row of a seed file's INSERT."""
    text = (SEED / f"{table}.sql").read_text(encoding="utf-8")
    body = text.split(" VALUES", 1)[1].split("ON CONFLICT", 1)[0]
    return [re.findall(r"'([^']*)'", line) for line in body.splitlines() if line.startswith("(")]


def loader_constant(name):
    tree = ast.parse(LOADER.read_text(encoding="utf-8"))
    values = {t.id: node.value for node in tree.body if isinstance(node, ast.Assign)
              for t in node.targets if isinstance(t, ast.Name)}
    def evaluate(node):
        if isinstance(node, ast.Name):
            return evaluate(values[node.id])
        if isinstance(node, ast.Tuple):
            out = []
            for item in node.elts:
                out += evaluate(item.value) if isinstance(item, ast.Starred) else [evaluate(item)]
            return out
        return ast.literal_eval(node)
    return evaluate(values[name])


def seeded_sections():
    form_id = next(r[0] for r in rows("g2p_intake_form_definitions") if r[2] == FORM)
    tabs = {r[0] for r in rows("g2p_intake_form_ui_tabs") if r[1] == form_id}
    return {r[2] for r in rows("g2p_intake_form_ui_tab_sections") if r[1] in tabs}


def test_every_section_the_sample_loader_saves_is_on_the_seeded_farmer_form():
    assert loader_constant("FORM") == FORM
    sections = loader_constant("FARMER_SECTIONS")
    assert len(sections) > 10
    assert [s for s in sections if s not in seeded_sections()] == []
