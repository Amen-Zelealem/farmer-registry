"""Coded values a partner writes on a draft or pending form, checked against Master Data.

The form's Submit checked its coded values (coded_values.py) and approval does not check them
again, so a value a partner writes on a form already submitted (pula_ingest.py, nrlais_ingest.py)
is checked here, as the form's own save would have. Only the values sent are checked.
"""
from ..register_domain.services.coded_values import CHOICES_BY_REGISTER


class InvalidFormValue(ValueError):
    """A coded value not on its Master Data list."""


class MasterDataUnavailable(RuntimeError):
    """Master Data could not be read: a temporary failure, for the sender to retry."""


async def check_coded_values(register: str, records: list[dict], what: str) -> None:
    """Refuse `records`' values that are not on their Master Data lists; `what` begins the message."""
    if register not in CHOICES_BY_REGISTER or not records:
        return
    from ..register_domain.services import _load
    from ..register_domain.services.coded_values import stored_value_check
    from ..register_domain.services.widget_rules import _Say

    _, _, messages = await _load()
    problems, unread = await stored_value_check(records, _Say(messages), register)
    if problems:
        raise InvalidFormValue(f"{what}: " + "; ".join(dict.fromkeys(problems)))
    if unread:
        raise MasterDataUnavailable(f"{what}: Master Data could not be read to check its coded values; "
                                    "send it again later")
