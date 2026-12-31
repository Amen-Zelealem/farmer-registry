"""awe_change_source.py: the registry's own NRLAIS and NIDP change requests carry change_source."""
import asyncio
import json
import re
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

EXT = Path(__file__).resolve().parents[1] / "src/openg2p_registry_farmer_extension"


class FakeAwe:
    async def start_change_request_workflow(self, session, change_request, change_payload, *, bearer_token,
                                            requester, skip_awe_when_token_missing=False):
        self.payload = change_payload


def _install():
    module = types.ModuleType("openg2p_registry_core.services.g2p_awe_integration_service")
    module.G2PAweIntegrationService = FakeAwe
    sys.modules[module.__name__] = module
    from openg2p_registry_farmer_extension import awe_change_source
    awe_change_source.install()
    awe_change_source.install()  # twice is once
    return awe_change_source


class ChangeSourceTests(unittest.TestCase):
    def setUp(self):
        self.module = _install()

    def start(self, source=None, **change_request):
        awe = FakeAwe()
        request = SimpleNamespace(**{"created_by": "officer", "source_partner_id": None, **change_request})

        async def run():
            await awe.start_change_request_workflow(None, request, [{"land_size": 1}], bearer_token="t",
                                                    requester=None)
        if source:
            with self.module.marked(source):
                asyncio.run(run())
        else:
            asyncio.run(run())
        return awe.payload

    def test_changes_made_inside_marked_carry_the_source(self):
        self.assertEqual(self.start("NRLAIS"), [{"land_size": 1}, {"change_source": "NRLAIS"}])
        self.assertEqual(self.start("NIDP"), [{"land_size": 1}, {"change_source": "NIDP"}])
        self.assertEqual(self.start(), [{"land_size": 1}])  # the mark ends with the block

    def test_what_a_staff_caller_sends_never_marks_a_change(self):
        from openg2p_registry_farmer_extension.external_integrations.nidp.ingest import NIDP_ACTOR
        from openg2p_registry_farmer_extension.external_integrations.nrlais.ingest import NRLAIS_ACTOR
        for spoofed in ({"created_by": NRLAIS_ACTOR}, {"created_by": NIDP_ACTOR},
                        {"source_partner_id": "oan-land-validate"}, {"source_partner_id": "nrlais-land-partner"}):
            self.assertEqual(self.start(**spoofed), [{"land_size": 1}], spoofed)

    def test_only_the_registrys_own_change_requests_are_marked(self):
        nrlais = (EXT / "external_integrations/nrlais/ingest.py").read_text(encoding="utf-8")
        nidp = (EXT / "external_integrations/nidp/ingest.py").read_text(encoding="utf-8")
        for text, source in ((nrlais, "NRLAIS"), (nidp, "NIDP")):
            self.assertEqual(text.count("with marked("), 1)
            block = text.split(f'with marked("{source}"):', 1)[1].split("\n\n", 1)[0]
            self.assertIn(".create_change_request(", block)

    def test_awe_skips_on_what_the_registry_sends(self):
        seed = (EXT / "awe_meta_data/61_partner_auto_approve.sql").read_text(encoding="utf-8")
        skip_if = json.loads(re.search(r"SET skip_if = '(.*?)'::json", seed, re.S).group(1))
        self.assertEqual(skip_if, {"or": [
            {"and": [{"==": [{"var": "change_source"}, "NRLAIS"]},
                     {"==": [{"var": "section_mnemonic"}, "farmer_lands"]}]},
            {"and": [{"==": [{"var": "change_source"}, "NIDP"]},
                     {"in": [{"var": "section_mnemonic"},
                             ["farmer_personal_details", "farmer_identity", "farmer_header", "farmer_photo"]]}]}]})
        bindings = (EXT / "meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql").read_text()
        self.assertIn("""|| '["change_source"]'::jsonb""", bindings)
        runtime = (EXT / "runtime.py").read_text(encoding="utf-8")
        self.assertIn("install_awe_change_source()", runtime)


if __name__ == "__main__":
    unittest.main()
