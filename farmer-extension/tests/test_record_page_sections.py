"""Seed-backed regressions for partner routing and typed Other visibility."""
import asyncio
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from definitions import META, rows, section, widgets  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REG = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
TAB = "farmer_farmer_tab"


def _nidp_module():
    spec = importlib.util.spec_from_file_location(
        "nidp_message_record_page", ROOT / "src/openg2p_registry_farmer_extension/external_integrations/nidp/message.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("section_id", [
    "farmer_personal_details", "farmer_location", "farmer_socio_economic_health",
])
def test_pula_registered_updates_lookup_seeded_original_sections(section_id, monkeypatch):
    pytest.importorskip("openg2p_registry_core")
    from openg2p_registry_core.services.g2p_register_change_request_service import G2PRegisterChangeRequestService
    from openg2p_registry_farmer_extension.external_integrations.pula import ingest as pula_ingest
    from openg2p_registry_farmer_extension.common import service_token as token_module

    attached = {row["section_id"]: row for row in rows("g2p_register_ui_tab_sections")}
    tab_row = attached.get(section_id)
    seeded_section = section(section_id)
    farmer = SimpleNamespace(internal_record_id="farmer-1", pula_id="ET-1")
    session = AsyncMock()
    found = MagicMock()
    found.scalars.return_value.all.return_value = [farmer]
    lookup = MagicMock()
    lookup.scalar.return_value = tab_row["tab_id"] if tab_row else None
    session.execute.side_effect = [found, lookup]
    session.get.return_value = SimpleNamespace(**seeded_section)
    monkeypatch.setattr(pula_ingest, "check_coded_values", AsyncMock())
    monkeypatch.setattr(pula_ingest, "refuse_pending", AsyncMock())
    monkeypatch.setattr(token_module, "service_token", AsyncMock(return_value="test-token"))
    create = AsyncMock(return_value=SimpleNamespace(change_request_id="change-1"))
    monkeypatch.setattr(G2PRegisterChangeRequestService, "get_component",
                        lambda: SimpleNamespace(create_change_request=create))
    payload = {"pula_id": "ET-1", "functional_record_id": "FR-0000000001", "import_source": "PULA",
               "section": section_id, "sections": {section_id: [{"first_name": "A"}]}}

    assert asyncio.run(pula_ingest.save_change_request(payload, session, "partner", "msg")) == "change-1"
    assert lookup.scalar.return_value == TAB
    assert create.await_args.args[0].tab_id == TAB
    assert create.await_args.args[0].section_id == section_id


def _nidp_sections(include_upgrade_copies=False):
    section_rows = rows("g2p_register_sections")
    tab_rows = rows("g2p_register_ui_tab_sections")
    farmer_sections = {row["section_id"]: row for row in section_rows
                       if row["register_id"] == REG and row["section_register_id"] == REG}
    tab_for = {sid: min(row["tab_id"] for row in tab_rows if row["section_id"] == sid)
               for sid in farmer_sections if any(row["section_id"] == sid for row in tab_rows)}
    result = [(sid, tab_for.get(sid), row["section_ui_schema"])
              for sid, row in sorted(farmer_sections.items())]
    if include_upgrade_copies:
        for source, copy in (("farmer_personal_details", "farmer_personal_details_record"),
                             ("farmer_location", "farmer_location_record"),
                             ("farmer_socio_economic_health", "farmer_socio_economic_health_record")):
            original = farmer_sections[source]
            result.append((copy, None, original["section_ui_schema"]))
        result.sort(key=lambda item: item[0])
    return result


@pytest.mark.parametrize("include_upgrade_copies", [False, True])
def test_fayda_route_uses_seeded_sections_approved_by_policy(include_upgrade_copies):
    module = _nidp_module()
    policy = (META.parent / "awe_meta_data/61_partner_auto_approve.sql").read_text(encoding="utf-8")
    listed = set(json.loads(re.search(r'\[("farmer_personal_details".*?)\]', policy, re.S).group(0)))
    changes, _ = module.route({"first_name": "New", "gender": "Female", "birth_date": "1990-01-02"},
                             _nidp_sections(include_upgrade_copies), REG,
                             {"first_name": "Old", "gender": "Male", "birth_date": "1980-01-01"})
    assert {change.section_id for change in changes} == {"farmer_personal_details"}
    assert all(change.section_id in listed for change in changes)


def _field_visible(section_id, field_id, location_id):
    schema = section(section_id)["section_ui_schema"]
    widget = next(item for item in widgets(schema) if item.get("widget-id") == field_id)
    if section_id == "farmer_additional_fields":
        action = widget["widget-data-options"]["actions"][0]
        return action["action"] != "hide" or action["condition"]["value"] not in location_id
    if widget.get("widget-variant") == "oan-location-other":
        return widget["oan-location-other"]["suffix"] in location_id
    actions = widget.get("widget-data-options", {}).get("actions", [])
    for action in actions:
        if action["action"] == "show":
            cond = action["condition"]
            if cond["value"] == "Other":
                return True
            if cond["value"] == "other":
                return True
    return True


@pytest.mark.parametrize("field_id,owner,location_id", [
    ("other_woreda", "farmer_additional_fields", "REGION_WOREDA_KEBELE"),
    ("other_kebele", "farmer_additional_fields", "REGION_WOREDA_KEBELE"),
    ("other_kebele", "farmer_location", "REGION_WOREDA_OTHER_KEBELE"),
    ("other_woreda", "farmer_location", "REGION_OTHER_WOREDA_OTHER_KEBELE"),
    ("other_kebele", "farmer_location", "REGION_OTHER_WOREDA_OTHER_KEBELE"),
    ("other_language", "farmer_personal_details", "REGION_WOREDA_KEBELE"),
    ("other_local_language", "farmer_personal_details", "REGION_WOREDA_KEBELE"),
    ("source_of_income_other", "farmer_socio_economic_health", "REGION_WOREDA_KEBELE"),
])
def test_typed_other_answer_is_visible_once_in_its_seeded_record_section(field_id, owner, location_id):
    attached = {row["section_id"] for row in rows("g2p_register_ui_tab_sections") if row["tab_id"] == TAB}
    visible = [sid for sid in attached if any(w.get("widget-id") == field_id and _field_visible(sid, field_id, location_id)
                                               for w in widgets(section(sid)["section_ui_schema"]))]
    assert visible == [owner]
