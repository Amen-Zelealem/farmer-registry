"""Verify Farmer intake photo and document metadata limits in the seeded sections.

Run by CI in the contracts job via ``ci/validation/validate.sh``
(``pytest test/unit``).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "farmer-extension/tests"))
import definitions  # noqa: E402

def _widgets(section_id):
    return list(definitions.widgets(definitions.section(section_id)["section_ui_schema"]))


def test_farmer_photo_metadata_limits():
    # The photo is shown in the data migration related fields.
    photo = next(w for w in _widgets("farmer_data_migration") if w.get("widget-variant") == "oan-farmer-photo")

    assert photo["widget-data-format"]["maxDimension"] == 750
    assert photo["widget-data-format"]["aspectRatio"] == "4:5"
    assert photo["widget-data-validation"]["maxSizeKb"] == 100


def test_land_certificate_metadata_limits():
    cert = next(w for w in _widgets("farmer_lands") if w.get("column-key") == "certificate_storage_id")

    assert cert["widget-data-options"]["maxSize"] == 2 * 1024 * 1024


def test_farmer_documents_max_size():
    # The identity document is in the Identity section, as the ODK form asks it; the other five kinds in Documents.
    slots = [w for section in ("farmer_identity", "farmer_documents") for w in _widgets(section)
             if (w.get("widget-data-options") or {}).get("maxSize")]

    assert len(slots) == 30  # five of each of six kinds
    for slot in slots:
        options = slot["widget-data-options"]
        assert set(options["accept"].split(",")) == {".pdf", ".jpg", ".jpeg", ".png"}
        assert options["maxSize"] == 2 * 1024 * 1024
