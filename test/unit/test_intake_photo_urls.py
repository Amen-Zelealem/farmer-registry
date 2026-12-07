"""A submitted or draft intake shows the farmer photo, whether the web form or ODK stored it.

The platform returns intake section records with mapped columns only, so a
record carries record_image_document_id and no record_image_url. The extension
wraps the platform's intake readers (g2p_intake_form_data_service.py) and adds
the URL of every named photo document. Both intake paths name the photo the same
way: the web form's photo widget uploads it as a document, and the ODK enricher
stores the ODK attachment as a document (odk/enricher.py store_file) and the
transform puts that document id in the farmer_photo section (odk/transform.py).

The module is loaded with the platform pieces it imports stubbed, so no
platform image is needed.
"""

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = "openg2p_registry_farmer_extension"
SERVICES = ROOT / "farmer-extension/src/openg2p_registry_farmer_extension/register_domain/services"
MODULE = f"{PKG}.register_domain.services.g2p_intake_form_data_service"


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeDocuments:
    def __init__(self, urls=None, error=None):
        self.urls = urls or {}
        self.error = error
        self.asked = []

    async def get_document_urls(self, session, document_ids):
        self.asked.append(list(document_ids))
        if self.error:
            raise self.error
        return {d: self.urls[d] for d in document_ids if d in self.urls}


class Payload:
    def __init__(self, records):
        self.records = records


def _module(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    return module


@pytest.fixture()
def photos(monkeypatch):
    documents = FakeDocuments()

    class Platform:
        async def get_intake_form_submission(self, submission):
            return types.SimpleNamespace(section_payloads=submission)

        async def get_submission_payload(self, submission):
            return types.SimpleNamespace(section_payloads=submission)

        async def get_tab_records(self, submission):
            return submission

    service = types.SimpleNamespace(get_component=lambda: documents)
    stubs = {
        "openg2p_fastapi_common": _module("openg2p_fastapi_common"),
        "openg2p_fastapi_common.context": _module("openg2p_fastapi_common.context",
                                                  dbengine=types.SimpleNamespace(get=lambda: None)),
        "openg2p_registry_core": _module("openg2p_registry_core"),
        "openg2p_registry_core.services": _module("openg2p_registry_core.services",
                                                  G2PDocumentService=service,
                                                  G2PIntakeFormDataService=Platform),
        "sqlalchemy": _module("sqlalchemy"),
        "sqlalchemy.ext": _module("sqlalchemy.ext"),
        "sqlalchemy.ext.asyncio": _module("sqlalchemy.ext.asyncio",
                                          async_sessionmaker=lambda *a, **k: FakeSession),
    }
    for name in (PKG, f"{PKG}.register_domain", f"{PKG}.register_domain.services"):
        package = _module(name)
        package.__path__ = []
        stubs[name] = package
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    for name in ("dci_photo", "g2p_intake_form_data_service"):
        full = f"{PKG}.register_domain.services.{name}"
        spec = importlib.util.spec_from_file_location(full, SERVICES / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full, module)
        spec.loader.exec_module(module)
    module = sys.modules[MODULE]
    module.install_record_image_url_resolution()
    return types.SimpleNamespace(module=module, documents=documents, platform=Platform)


def odk_submission(document_id):
    """The farmer_photo section of an ODK intake: the enricher's document id."""
    return [Payload([{"first_name": "Abebe"}]), Payload([{"record_image_document_id": document_id}])]


def test_odk_photo_gets_its_url_on_every_reader(photos):
    photos.documents.urls = {"odk-doc": "https://minio/documents/odk-doc"}
    platform = photos.platform()
    for reader in ("get_intake_form_submission", "get_submission_payload", "get_tab_records"):
        submission = odk_submission("odk-doc")
        asyncio.run(getattr(platform, reader)(submission))
        assert submission[1].records[0]["record_image_url"] == "https://minio/documents/odk-doc", reader
        assert "record_image_url" not in submission[0].records[0]


def test_web_draft_photo_gets_its_url(photos):
    photos.documents.urls = {"web-doc": "https://minio/documents/web-doc"}
    draft = [Payload([{"record_image_document_id": "web-doc"}])]
    asyncio.run(photos.platform().get_submission_payload(draft))
    assert draft[0].records[0]["record_image_url"] == "https://minio/documents/web-doc"


def test_no_photo_asks_nothing(photos):
    asyncio.run(photos.platform().get_tab_records([Payload([{"first_name": "Abebe"}])]))
    assert photos.documents.asked == []


def test_unreadable_store_leaves_the_photo_out(photos):
    photos.documents.error = RuntimeError("store down")
    submission = odk_submission("odk-doc")
    asyncio.run(photos.platform().get_intake_form_submission(submission))
    assert "record_image_url" not in submission[1].records[0]


def test_installed_once(photos):
    first = photos.platform.get_tab_records
    photos.module.install_record_image_url_resolution()
    assert photos.platform.get_tab_records is first


def test_a_renamed_reader_fails_startup(photos):
    del photos.platform.get_tab_records
    with pytest.raises(AttributeError, match="get_tab_records"):
        photos.module.install_record_image_url_resolution()
