"""Check a bulk upload file before it is stored.

The staff portal's "Import from file" uploads the file to the platform's
``import-files`` bucket through ``/documents/upload_documents``. The platform
validates the ``documents`` and ``templates`` buckets but stores import files
as they come, so an image, a PDF or a file of any size was accepted and only
failed later in the import worker, with no message to the person who uploaded
it.

The Farmer import template maps flat rows from ``.xlsx`` or ``.csv``
(docs/file-import.md). This service checks, before anything is stored:

- the file name has one allowed extension (platform ``validate_filename``);
- the size is within the limit (platform ``enforce_size``);
- the content is what the extension says: an Excel workbook is a zip package
  with a workbook part, a CSV is UTF-8 text.

A refused file raises the platform's document validation errors, which the
upload endpoint returns as an error response with a readable message. The
allowed extensions and the size limit are settings
(``REGISTRY_EXTENSIONS_IMPORT_FILE_UPLOAD_ALLOWED_EXTENSIONS``,
``REGISTRY_EXTENSIONS_IMPORT_FILE_UPLOAD_MAX_BYTES``).

The service is registered in front of the platform's document service, the
same way the platform resolves any component, so every other bucket keeps the
platform's own checks.
"""
from __future__ import annotations

import io
import logging
import zipfile

from openg2p_fastapi_common.context import component_registry
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.helpers.file_validation import (
    enforce_size,
    parse_csv_set,
    validate_filename,
)
from openg2p_registry_core.models.enum import DocumentBucket
from openg2p_registry_core.services import G2PDocumentService

_logger = logging.getLogger("oan-import-file-upload")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MIME = "text/csv"

# Leading bytes of formats that are never a CSV, even when renamed to .csv.
_BINARY_SIGNATURES = (
    b"%PDF",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"GIF8",
    b"PK\x03\x04",
    b"\xd0\xcf\x11\xe0",
    b"RIFF",
)


def _refuse(code: G2PRegistryErrorCodes, message: str):
    raise G2PRegistryException(code=code.value[1], message=message)


def _readable_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB".replace(".0 MB", " MB")
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} bytes"


def _check_xlsx(data: bytes, filename: str) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            names = set(package.namelist())
    except (zipfile.BadZipFile, ValueError):
        names = set()
    if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
        _refuse(
            G2PRegistryErrorCodes.INVALID_FILE_CONTENT,
            f"'{filename}' is not an Excel workbook. Save the file from the import template as .xlsx.",
        )
    return XLSX_MIME


def _check_csv(data: bytes, filename: str) -> str:
    if data.startswith(_BINARY_SIGNATURES) or b"\x00" in data[:4096]:
        _refuse(
            G2PRegistryErrorCodes.INVALID_FILE_CONTENT,
            f"'{filename}' is not a CSV text file. Save the file from the import template as .csv or .xlsx.",
        )
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        _refuse(
            G2PRegistryErrorCodes.INVALID_FILE_CONTENT,
            f"'{filename}' is not UTF-8 text. Save the CSV with UTF-8 encoding, or upload the .xlsx template.",
        )
    return CSV_MIME


_CONTENT_CHECKS = {"xlsx": _check_xlsx, "csv": _check_csv}


def check_import_file_name(filename: str | None, allowed_extensions) -> tuple[str, str]:
    """Return the cleaned name and its extension; raise when it cannot be imported."""
    allowed = {extension for extension in allowed_extensions if extension in _CONTENT_CHECKS}
    allowed_text = ", ".join(f".{extension}" for extension in sorted(allowed))
    name = (filename or "").strip()
    if not name:
        _refuse(G2PRegistryErrorCodes.INVALID_FILE_NAME, "The file has no name.")
    try:
        extension = validate_filename(name, allowed, require_single_extension=False)
    except G2PRegistryException:
        _refuse(
            G2PRegistryErrorCodes.INVALID_FILE_TYPE,
            f"'{name}' cannot be imported. Upload a {allowed_text} file made from the import template.",
        )
    return name, extension


def _refuse_size(name: str, size_text: str, max_bytes: int):
    _refuse(
        G2PRegistryErrorCodes.FILE_TOO_LARGE,
        f"'{name}' is {size_text}; the largest file that can be imported is "
        f"{_readable_size(max_bytes)}. Split the rows into smaller files.",
    )


def check_import_file_content(data: bytes, name: str, extension: str, max_bytes: int) -> str:
    """Return the content type of an acceptable import file; raise when it is refused."""
    if not data:
        _refuse(G2PRegistryErrorCodes.INVALID_FILE_CONTENT, f"'{name}' is empty.")
    try:
        enforce_size(len(data), max_bytes=max_bytes)
    except G2PRegistryException:
        _refuse_size(name, _readable_size(len(data)), max_bytes)
    return _CONTENT_CHECKS[extension](data, name)


def validate_import_file(data: bytes, filename: str | None, allowed_extensions, max_bytes: int) -> str:
    """Name, size and content checks on bytes already in memory."""
    name, extension = check_import_file_name(filename, allowed_extensions)
    return check_import_file_content(data, name, extension, max_bytes)


_READ_CHUNK = 64 * 1024


async def read_import_upload(document, name: str, max_bytes: int) -> bytes:
    """Read an upload without holding more than ``max_bytes + 1`` bytes of it.

    The declared size refuses a large file before any byte is read; without
    one the file is read in chunks and refused as soon as it passes the limit.
    """
    declared = getattr(document, "size", None)
    if isinstance(declared, int) and declared > max_bytes:
        _refuse_size(name, _readable_size(declared), max_bytes)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await document.read(min(_READ_CHUNK, max_bytes + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            _refuse_size(name, f"more than {_readable_size(max_bytes)}", max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


class ImportFileCheckingDocumentService(G2PDocumentService):
    """The platform document service, with the import-file checks above."""

    def __init__(self, allowed_extensions: str, max_bytes: int, **kwargs):
        super().__init__(**kwargs)
        self.import_allowed_extensions = parse_csv_set(allowed_extensions)
        self.import_max_bytes = max_bytes

    async def upload_documents(self, documents, bucket, created_by):
        if bucket == DocumentBucket.IMPORT_FILES:
            for document in documents:
                name, extension = check_import_file_name(document.filename, self.import_allowed_extensions)
                data = await read_import_upload(document, name, self.import_max_bytes)
                await document.seek(0)
                check_import_file_content(data, name, extension, self.import_max_bytes)
        return await super().upload_documents(documents, bucket, created_by)


def install() -> None:
    """Idempotent: one instance, ahead of the platform's document service."""
    from .config import Settings

    settings = Settings.get_config()
    service = next(
        (item for item in component_registry if isinstance(item, ImportFileCheckingDocumentService)),
        None,
    )
    if service is None:
        service = ImportFileCheckingDocumentService(
            allowed_extensions=settings.import_file_upload_allowed_extensions,
            max_bytes=settings.import_file_upload_max_bytes,
        )
    component_registry.remove(service)
    first = next(
        (index for index, item in enumerate(component_registry) if isinstance(item, G2PDocumentService)),
        len(component_registry),
    )
    component_registry.insert(first, service)
    _logger.info(
        "Import files are checked on upload: %s, at most %s bytes",
        ",".join(sorted(service.import_allowed_extensions)),
        service.import_max_bytes,
    )
