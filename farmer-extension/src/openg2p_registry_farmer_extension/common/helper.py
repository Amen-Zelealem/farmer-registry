"""Stateless helpers the Pula, NRLAIS and NIDP integrations share: each takes its inputs and returns a result.
Steps that read or write the registry are in records.py."""
import json
import re
from typing import Any

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException

# --- Partner messages ---------------------------------------------------------------------------

INTAKE_FORM_PREFIX = "intake-form:"  # a message saved on a form answers with this, not a change request id
MAX_MESSAGE_BYTES = 1024 * 1024  # a whole signed envelope; a parcel shape is its only large value


class InvalidNrlaisMessage(ValueError):
    """A partner envelope that is not valid JSON, too large, or not one DCI record."""


def check_size(envelope: Any) -> None:
    """Refuse an envelope larger than MAX_MESSAGE_BYTES, before any other work on it."""
    try:
        size = len(json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise InvalidNrlaisMessage("NRLAIS message: the body is not JSON") from None
    if size > MAX_MESSAGE_BYTES:
        raise InvalidNrlaisMessage(f"NRLAIS message: the body is larger than {MAX_MESSAGE_BYTES} bytes")


def payload_of(envelope: Any) -> Any:
    """The envelope's only record, search_response[0].data.reg_records[0]."""
    try:
        (response,) = envelope["body"]["message"]["search_response"]
        (record,) = response["data"]["reg_records"]
    except (KeyError, TypeError, ValueError):
        raise InvalidNrlaisMessage(
            "NRLAIS message: send one record in message.search_response[0].data.reg_records") from None
    return record


def message_of(envelope):
    """The envelope's body.message, or None."""
    body = envelope.get("body") if isinstance(envelope, dict) else None
    return body.get("message") if isinstance(body, dict) else None


def invalid_request(message: str) -> G2PRegistryException:
    """The registry's INVALID_REQUEST error with this message."""
    return G2PRegistryException(code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1], message=message)


# --- Farmer ID ----------------------------------------------------------------------------------

FARMER_ID_FORMAT = "Farmer ID must be FR- followed by exactly 10 digits"


def is_farmer_id(value: object) -> bool:
    """True for a Farmer ID: FR- followed by exactly 10 digits."""
    return isinstance(value, str) and re.fullmatch(r"FR-[0-9]{10}", value) is not None
