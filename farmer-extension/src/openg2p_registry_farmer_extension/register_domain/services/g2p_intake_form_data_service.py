"""The farmer photo on intake submission reads.

The platform builds intake section payloads with ``_serialize_model``, which
emits mapped columns only. ``record_image_url`` is not a column: it is a
presigned URL added at read time, as the register reads do. Without it a
submitted request, and a reopened draft, carry only
``record_image_document_id`` and the photo section has nothing to show.

The readers are wrapped on the platform class, not overridden in a subclass:
``get_component`` returns the first instance registered, which in the staff API
is the platform's own. The platform files stay unchanged.
"""

import functools
import logging

from openg2p_fastapi_common.context import dbengine
from openg2p_registry_core.services import G2PDocumentService, G2PIntakeFormDataService
from sqlalchemy.ext.asyncio import async_sessionmaker

from .dci_photo import add_record_image_urls

_logger = logging.getLogger("g2p-intake-form-data-service")

# Every platform method that returns intake section records to a screen.
SECTION_PAYLOAD_READERS = (
    "get_intake_form_submission",
    "get_submission_payload",
    "get_tab_records",
)

_INSTALLED_MARKER = "_farmer_resolves_record_image_urls"


async def attach_record_image_urls(section_payloads) -> None:
    """Add record_image_url to every intake record naming a photo document.

    A failure leaves the URLs out: the submission is still worth showing.
    """
    records = [
        record
        for item in (section_payloads or [])
        for record in (getattr(item, "records", None) or [])
        if record.get("record_image_document_id")
    ]
    if not records:
        return

    try:
        # The platform readers close their session before returning.
        session_maker = async_sessionmaker(dbengine.get(), expire_on_commit=False)
        async with session_maker() as session:
            urls = await G2PDocumentService.get_component().get_document_urls(
                session,
                [record["record_image_document_id"] for record in records],
            )
    except Exception as error:  # noqa: BLE001
        _logger.warning("Could not resolve intake photo URLs: %s", type(error).__name__)
        return

    add_record_image_urls(records, urls)


def _with_record_image_urls(reader):
    @functools.wraps(reader)
    async def wrapper(*args, **kwargs):
        result = await reader(*args, **kwargs)
        # get_tab_records returns the section payloads; the others wrap them.
        await attach_record_image_urls(getattr(result, "section_payloads", result))
        return result

    setattr(wrapper, _INSTALLED_MARKER, True)
    return wrapper


def install_record_image_url_resolution() -> None:
    """Wrap the intake readers once. A reader the platform renamed fails startup."""
    for name in SECTION_PAYLOAD_READERS:
        reader = getattr(G2PIntakeFormDataService, name, None)
        if reader is None:
            raise AttributeError(
                f"G2PIntakeFormDataService.{name} no longer exists; "
                "re-anchor the intake photo URLs to the pinned platform."
            )
        if not getattr(reader, _INSTALLED_MARKER, False):
            setattr(G2PIntakeFormDataService, name, _with_record_image_urls(reader))
