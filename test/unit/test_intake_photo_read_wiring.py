"""The intake photo URL resolution stays wired into the extension.

The platform returns intake submission records with mapped columns only, so a
submission shows its photo only while the extension adds record_image_url on
read. The behaviour itself is tested against the platform in
test/runtime/extension/test_intake_record_image_urls.py, which CI does not run,
so this checks the wiring without the platform installed.
"""

import ast
from pathlib import Path

PACKAGE = (
    Path(__file__).resolve().parents[2]
    / "farmer-extension/src/openg2p_registry_farmer_extension"
)
INSTALL = "install_record_image_url_resolution"


def test_runtime_install_resolves_intake_photo_urls():
    tree = ast.parse((PACKAGE / "runtime.py").read_text(encoding="utf-8"))
    install = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "install"
    )
    called = {
        node.func.id for node in ast.walk(install)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert INSTALL in called
    assert (PACKAGE / "register_domain/services/g2p_intake_form_data_service.py").is_file()
