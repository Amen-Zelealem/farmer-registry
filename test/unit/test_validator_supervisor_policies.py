"""Farmer and Household approvals: the role-based validator-supervisor policies and their bindings.

Two sequential stages, each completed by one decision from the stage's role or from Operations Administrator:
L1 is the Data Validator (change requests) or the Intake Validator (intake forms), L2 is the Data Supervisor.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension"
AWE = EXT / "awe_meta_data"
BINDINGS = EXT / "meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql"
CLIENT = "farmer-registry-staff-portal"
POLICIES = {
    "registry.change_request.farmer.validator-supervisor": ("registry.change_request", "Data Validator"),
    "registry.change_request.household.validator-supervisor": ("registry.change_request", "Data Validator"),
    "registry.intake_form.farmer.validator-supervisor": ("registry.intake_form", "Intake Validator"),
    "registry.intake_form.household.validator-supervisor": ("registry.intake_form", "Intake Validator"),
}
# The bindings that must reach every environment under these keys: config id -> policy key.
BOUND = {
    "42bd3bee-990c-43bf-9255-658f37ed14fb": "registry.change_request.farmer.validator-supervisor",
    "ac2587c4-7505-43b7-9f5d-70eefc34b906": "registry.intake_form.farmer.validator-supervisor",
    "5e6e0e01-a934-4a02-86eb-d988740fb1da": "registry.intake_form.farmer.validator-supervisor",
    "b4d9d72c-cdf8-45c9-a37c-f7f86da1df34": "registry.change_request.household.validator-supervisor",
    "d8e9f0a1-b2c3-4567-8901-234567890abc": "registry.intake_form.household.validator-supervisor",
}


def test_the_policies_are_seeded_active_without_segregation_restrictions():
    sql = (AWE / "10_approval_policy.sql").read_text()
    for key, (artifact, _) in POLICIES.items():
        row = re.search(rf"\('[0-9a-f-]{{36}}','{re.escape(key)}',1,'[^']+',NULL,'active','{artifact}','seed',(\w+),(\w+),", sql)
        assert row, key
        assert row.groups() == ("FALSE", "FALSE"), "self approval and repeat approvers are allowed"
    assert "ON CONFLICT (policy_key,version) DO NOTHING" in sql, "a policy edited in AWE must survive a re-seed"


def test_every_policy_has_two_one_decision_stages():
    sql = (AWE / "20_approval_stage.sql").read_text()
    for key, (_, first) in POLICIES.items():
        stages = re.findall(rf"\('[0-9a-f-]{{36}}','{re.escape(key)}',(\d+),'([^']+)'\)", sql)
        assert stages == [("1", f"L1 - {first}"), ("2", "L2 - Data Supervisor")], key
    # any-n with one decision, no 'all' mode, as in the default stages
    assert "'all'" not in sql and sql.count("'any-n',1,") == 2


def test_each_stage_is_decided_by_its_role_or_operations_administrator():
    sql = (AWE / "30_approver_rule.sql").read_text()
    rules = re.findall(r"\('([0-9a-f-]{36})','([^']+)',(\d+),'(\{\"role\": [^']+)'\)", sql)
    assert len({i for i, *_ in rules}) == len(rules), "every approver rule needs its own stable id"
    for key, (_, first) in POLICIES.items():
        for order, role in ((1, first), (2, "Data Supervisor")):
            found = sorted(v for _, k, o, v in rules if k == key and int(o) == order)
            assert found == sorted([f'{{"role": "{role}", "client": "{CLIENT}"}}',
                                    f'{{"role": "Operations Administrator", "client": "{CLIENT}"}}']), (key, order)
    assert "r.rule_type='role'" in sql and "ON CONFLICT (id) DO NOTHING" in sql


def test_pula_and_partner_behaviour_covers_the_farmer_policies():
    pula = (AWE / "60_pula_approver.sql").read_text()
    for key in ("registry.intake_form.farmer.validator-supervisor", "registry.change_request.farmer.validator-supervisor"):
        assert f"'{key}'" in pula, key
    for key in ("registry.intake_form.household.validator-supervisor", "registry.change_request.household.validator-supervisor"):
        assert f"'{key}'" not in pula, "Pula only imports farmers"
    partner = (AWE / "61_partner_auto_approve.sql").read_text()
    # the NRLAIS land and NIDP profile changes skip both stages of the farmer change-request policy
    assert "'registry.change_request.farmer.validator-supervisor'" in partner
    assert "'registry.change_request.household.validator-supervisor'" not in partner
    assert partner.count("UPDATE public.approval_stage") == 1 and '"NRLAIS"' in partner and '"NIDP"' in partner


def test_the_bindings_use_the_policies_and_are_rewritten_on_every_seed():
    sql = BINDINGS.read_text()
    statements = {config_id: s for s in sql.split(";") for config_id in BOUND if config_id in s}
    assert set(statements) == set(BOUND)
    for config_id, key in BOUND.items():
        assert f"'{key}'" in statements[config_id], config_id
        assert "DO UPDATE SET" in statements[config_id], f"{config_id} must be rewritten on every seed"
    # the context the Pula and partner rules read follows the policies
    for key in ("registry.intake_form.farmer.validator-supervisor", "registry.change_request.farmer.validator-supervisor"):
        assert sql.count(f"'{key}'") >= 3
    assert ".default'" not in "".join(re.findall(r"'registry\.(?:change_request|intake_form)\.household[^']*'", sql))
