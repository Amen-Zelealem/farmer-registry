"""Bulk upload files are checked before the platform stores them.

Runs inside the staff-api image (ci/build/images.sh), where the platform
packages are installed.
"""
import asyncio
import io
import unittest
import zipfile
from pathlib import Path

from openg2p_fastapi_common.context import component_registry
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models.enum import DocumentBucket
from openg2p_registry_core.services import G2PDocumentService

from openg2p_registry_farmer_extension import import_file_upload
from openg2p_registry_farmer_extension.import_file_upload import (
    ImportFileCheckingDocumentService,
    validate_import_file,
)

TEMPLATES = Path(__file__).resolve().parents[2] / "import-templates"
ALLOWED = {"xlsx", "csv"}
LIMIT = 5 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%QA-VERIFY\n"


def code(exc):
    return exc.exception.code


class ValidateImportFile(unittest.TestCase):
    def test_template_workbook_and_csv_are_accepted(self):
        xlsx = (TEMPLATES / "farmer_intake_import_template.xlsx").read_bytes()
        csv = (TEMPLATES / "farmer_intake_import_template.csv").read_bytes()
        self.assertEqual(validate_import_file(xlsx, "farmers.xlsx", ALLOWED, LIMIT), import_file_upload.XLSX_MIME)
        self.assertEqual(validate_import_file(csv, "farmers.csv", ALLOWED, LIMIT), "text/csv")
        self.assertEqual(validate_import_file(b"\xef\xbb\xbfa,b\n1,2\n", "FARMERS.CSV", ALLOWED, LIMIT), "text/csv")

    def test_images_and_pdf_are_refused_by_extension(self):
        for data, name in ((PNG, "photo.png"), (JPEG, "photo.jpg"), (PDF, "list.pdf")):
            with self.assertRaises(G2PRegistryException) as exc:
                validate_import_file(data, name, ALLOWED, LIMIT)
            self.assertEqual(code(exc), G2PRegistryErrorCodes.INVALID_FILE_TYPE.value[1])
            self.assertIn(".csv, .xlsx", exc.exception.message)

    def test_renamed_files_are_refused_by_content(self):
        cases = ((PNG, "photo.csv"), (PDF, "list.csv"), (PNG, "photo.xlsx"), (b"a,b\n", "text.xlsx"))
        for data, name in cases:
            with self.assertRaises(G2PRegistryException) as exc:
                validate_import_file(data, name, ALLOWED, LIMIT)
            self.assertEqual(code(exc), G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1], name)

    def test_zip_that_is_not_a_workbook_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as package:
            package.writestr("readme.txt", "QA-VERIFY")
        with self.assertRaises(G2PRegistryException) as exc:
            validate_import_file(buffer.getvalue(), "archive.xlsx", ALLOWED, LIMIT)
        self.assertEqual(code(exc), G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1])

    def test_non_utf8_csv_is_refused(self):
        with self.assertRaises(G2PRegistryException) as exc:
            validate_import_file("name\nCafé\n".encode("latin-1"), "farmers.csv", ALLOWED, LIMIT)
        self.assertEqual(code(exc), G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1])

    def test_size_limit(self):
        data = b"a,b\n" + b"1,2\n" * 300
        self.assertEqual(validate_import_file(data, "small.csv", ALLOWED, len(data)), "text/csv")
        with self.assertRaises(G2PRegistryException) as exc:
            validate_import_file(data + b"3,4\n", "large.csv", ALLOWED, len(data))
        self.assertEqual(code(exc), G2PRegistryErrorCodes.FILE_TOO_LARGE.value[1])

    def test_empty_and_unnamed_files_are_refused(self):
        with self.assertRaises(G2PRegistryException):
            validate_import_file(b"", "empty.csv", ALLOWED, LIMIT)
        with self.assertRaises(G2PRegistryException):
            validate_import_file(b"a,b\n", None, ALLOWED, LIMIT)


class FakeUpload:
    def __init__(self, data, filename, size=None):
        self._data = data
        self.filename = filename
        self.size = size
        self.position = 0
        self.bytes_read = 0

    async def read(self, size=-1):
        end = len(self._data) if size is None or size < 0 else min(len(self._data), self.position + size)
        chunk = self._data[self.position:end]
        self.position = end
        self.bytes_read += len(chunk)
        return chunk

    async def seek(self, offset):
        self.position = offset


class OversizedUploadIsNotBuffered(unittest.TestCase):
    LIMIT = 100_000

    def _refused(self, upload):
        service = ImportFileCheckingDocumentService("xlsx,csv", self.LIMIT)
        with self.assertRaises(G2PRegistryException) as exc:
            asyncio.run(service.upload_documents([upload], DocumentBucket.IMPORT_FILES, "qa"))
        self.assertEqual(exc.exception.code, G2PRegistryErrorCodes.FILE_TOO_LARGE.value[1])
        return upload

    def test_declared_size_refuses_before_reading(self):
        upload = self._refused(FakeUpload(b"a,b\n" * 1_000_000, "big.csv", size=4_000_000))
        self.assertEqual(upload.bytes_read, 0)

    def test_without_declared_size_reading_stops_past_the_limit(self):
        upload = self._refused(FakeUpload(b"a,b\n" * 1_000_000, "big.csv"))
        self.assertLessEqual(upload.bytes_read, self.LIMIT + 1)

    def test_file_at_the_limit_is_read_whole(self):
        data = b"a,b\n" * (self.LIMIT // 4)
        upload = FakeUpload(data, "edge.csv")
        name_ext = import_file_upload.check_import_file_name(upload.filename, {"csv"})
        self.assertEqual(asyncio.run(import_file_upload.read_import_upload(upload, name_ext[0], self.LIMIT)), data)

    def test_wrong_extension_is_refused_before_reading(self):
        service = ImportFileCheckingDocumentService("xlsx,csv", self.LIMIT)
        upload = FakeUpload(PNG, "photo.png")
        with self.assertRaises(G2PRegistryException):
            asyncio.run(service.upload_documents([upload], DocumentBucket.IMPORT_FILES, "qa"))
        self.assertEqual(upload.bytes_read, 0)


class DocumentServiceRegistration(unittest.TestCase):
    def setUp(self):
        self.saved = list(component_registry)
        # Services built directly by other tests also join the registry.
        component_registry[:] = [
            item for item in component_registry if not isinstance(item, ImportFileCheckingDocumentService)
        ]

    def tearDown(self):
        component_registry[:] = self.saved

    def test_checking_service_is_resolved_first_and_installed_once(self):
        G2PDocumentService()
        import_file_upload.install()
        import_file_upload.install()
        self.assertIsInstance(G2PDocumentService.get_component(), ImportFileCheckingDocumentService)
        self.assertEqual(
            sum(isinstance(item, ImportFileCheckingDocumentService) for item in component_registry), 1
        )

    def test_only_import_files_are_checked(self):
        calls = []

        async def platform_upload(self, documents, bucket, created_by):
            calls.append((bucket, [document.position for document in documents]))
            return "stored"

        service = ImportFileCheckingDocumentService("xlsx,csv", LIMIT)
        original = G2PDocumentService.upload_documents
        G2PDocumentService.upload_documents = platform_upload
        try:
            with self.assertRaises(G2PRegistryException):
                asyncio.run(service.upload_documents([FakeUpload(PNG, "photo.png")], DocumentBucket.IMPORT_FILES, "qa"))
            self.assertEqual(calls, [])

            result = asyncio.run(
                service.upload_documents([FakeUpload(b"a,b\n1,2\n", "ok.csv")], DocumentBucket.IMPORT_FILES, "qa")
            )
            self.assertEqual(result, "stored")
            self.assertEqual(calls[-1], (DocumentBucket.IMPORT_FILES, [0]))

            asyncio.run(service.upload_documents([FakeUpload(PNG, "photo.png")], DocumentBucket.DOCUMENTS, "qa"))
            self.assertEqual(calls[-1][0], DocumentBucket.DOCUMENTS)
        finally:
            G2PDocumentService.upload_documents = original


if __name__ == "__main__":
    unittest.main()
