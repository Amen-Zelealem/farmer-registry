"""The two "require" rules that stand in for a list of codes.

A rule has one condition, so a list ("owner or tenant", "crop or mixed") is written with the
`contains` and `notContains` operators on the stored code. They hold only while the codes of
the Master Data list keep their shape: a new code that matches by accident would make the
field required where the ODK form does not, and an ingested farmer without it would be held
as a draft. This fails when such a code is added to the seeded lists.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXTENSION = REPO / "farmer-extension/src/openg2p_registry_farmer_extension"
CODES = EXTENSION / "data_migrations/87_zz_codelist_codes.sql"
SECTIONS = EXTENSION / "meta_data/register-metadata/g2p_register_sections.sql"


def stored_codes(attribute: str) -> set[str]:
    rows = re.findall(r"\('%s', '[A-Z_0-9]+', '([^']+)'\)" % attribute, CODES.read_text(encoding="utf-8"))
    assert rows, f"no {attribute} codes found in {CODES.name}"
    return set(rows)


def rule_values(operator: str, field: str) -> set[str]:
    text = SECTIONS.read_text(encoding="utf-8")
    pattern = r'"field": "(?:[^"]*\.)?%s", "operator": "%s", "value": "([^"]*)"' % (field, operator)
    return set(re.findall(pattern, text))


def test_certificate_is_required_for_an_owner_or_a_tenant_only():
    assert rule_values("contains", "land_ownership_type") == {"n"}
    matching = {code for code in stored_codes("LAND_OWNERSHIP_TYPE") if "n" in code}
    assert matching == {"owner", "tenant"}, (
        f"ODK requires the certificate for an owner or a tenant; the codes containing 'n' are {sorted(matching)}")


def test_commodities_are_required_for_crop_and_mixed_farming_only():
    values = rule_values("notContains", "farming_type")
    assert values == {"livestock"}, "the commodities rule changed: update this check with it"
    not_livestock = {code for code in stored_codes("FARMING_TYPE") if "livestock" not in code}
    assert not_livestock == {"crop_farming", "mixed_farming"}, (
        f"ODK requires the commodities for crop or mixed farming; the codes without 'livestock' are {sorted(not_livestock)}")


def test_livestock_types_are_required_for_livestock_farming_only():
    assert rule_values("equals", "farming_type") >= {"livestock_farming"}
