"""Coded values checked against their Master Data lists, refused when they are not on the list.

Every coded field the form offers from a Master Data list (education level,
source of income, land ownership, relationship to the head, ...) and the
location from the Master Data geography are checked here, against Master Data
itself: the registry keeps no copy of the lists, so a code Master Data adds or
renames needs no code change here. Core checks coded values only when its own
switch is on, so without this a request that carried another code was saved
and later showed as a raw code. These checks run for every channel from each
register's `validate_domain_attributes` (web save, change request, validate,
submit), and say which field, what is wrong and what to do.

Master Data is read through core's own client. When it cannot be read the
check is skipped with a warning, so an outage never blocks a save; Submit
(finalize) does not skip it: `stored_value_check` checks every stored value
again (a section saved during an outage was never checked) and says, from the
same single read, whether any value could not be checked, which makes the form
wait, as a draft with the reason. An answer from Master Data that is empty,
malformed or possibly cut off counts as not read, whole: a list with one bad
row, or a geography that is not a map of location ids, is never checked
against in part.

This module has no framework imports at load time, so it can be tested alone.
"""

import asyncio
import logging
import re
import time

_logger = logging.getLogger("oan-coded-values")

# register -> field -> (Master Data list, label key, English label when the key has no text).
# The list is the one the field's form widget offers (its widget-data-source
# attribute_id); tests/test_codelist_codes.py keeps the two in step.
CHOICES_BY_REGISTER = {
    "Farmer": {
        "gender": ("GENDER", "gender", "Gender"),
        "language_spoken": ("LANGUAGE", "farmers_language", "Farmer's language"),
        "mother_tongue": ("LANGUAGE", "mother_tongue", "Primary language (mother tongue)"),
        "local_language": ("LANGUAGE", "local_language", "Local language"),
        "marital_status": ("MARITAL_STATUS", "marital_status", "Marital status"),
        "education_level": ("EDUCATION_LEVEL", "education_level", "Education level"),
        "source_of_income": ("SOURCE_OF_INCOME", "source_of_income", "Source of income"),
        "disability_type": ("DISABILITY_DOMAIN", "disability_type", "Disability type"),
        "disability_severity": ("DISABILITY_SEVERITY", "disability_severity", "Disability severity"),
        "relationship_to_head": ("RELATIONSHIP_TO_HEAD", "relationship_to_the_head", "Relationship to the head"),
    },
    "HouseholdMember": {
        "relationship_to_the_head": ("RELATIONSHIP_TO_HEAD", "relationship_to_the_head", "Relationship to the head"),
    },
    # current_land_use is not checked: Gen 1 holds the land system's own wording (Rain fed annual
    # crops, Built up area, ...), which the CURRENT_LAND_USE list does not have. The form still offers the list.
    "Land": {
        "land_ownership_type": ("LAND_OWNERSHIP_TYPE", "land_ownership_type", "Land ownership type"),
        "unit": ("LAND_SIZE_UNIT", "unit", "Unit"),
        "farming_type": ("FARMING_TYPE", "farming_type", "Farming type"),
    },
    "Crop": {
        "end_use": ("CROP_END_USE", "end_use", "End use"),
    },
    "Livestock": {
        "livestock_system": ("LIVESTOCK_SYSTEM", "livestock_system", "Livestock system"),
    },
    "MembershipDetails": {
        "farmer_cluster_role": ("FARMER_CLUSTER_ROLE", "farmer_cluster_role", "Farmer cluster role"),
    },
}
CHOICES = CHOICES_BY_REGISTER["Farmer"]

_TTL_SECONDS = 300
MAX_LISTED = 10
_cache: dict = {}


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def choice_problems(record: dict, say, lists: dict[str, dict[str, str]], choices: dict | None = None) -> list[str]:
    """One sentence per coded field of the record whose value is not on its list.

    `lists` maps a Master Data list to {code: text shown}; a list that is
    missing or empty cannot say what is wrong and is not judged. `choices` is
    the register's entry of CHOICES_BY_REGISTER (the Farmer's by default).
    """
    problems = []
    for field, (attribute, label_key, label) in (CHOICES if choices is None else choices).items():
        value = record.get(field)
        choices = lists.get(attribute)
        if _blank(value) or not choices or not isinstance(value, str):
            continue
        if value.strip() in choices:
            continue
        shown = [str(text) for text in choices.values()]
        listed = ", ".join(shown[:MAX_LISTED])
        if len(shown) > MAX_LISTED:
            listed += f" and {len(shown) - MAX_LISTED} more"
        problems.append(say("rule_choice", label=say.text(label_key, label), choices=listed))
    return problems


def fayda_problem(record: dict, say) -> str | None:
    """Has national ID answered Yes with no Fayda ID to show for it.

    The Fayda ID takes the FAN only, so a FIN (the record's fin, sent by ODK, a file
    import or a partner) counts as well. A record that does not carry the Fayda ID at
    all (a partial change of an existing record) is not judged.
    """
    answer = record.get("has_national_id")
    yes = answer is True or (isinstance(answer, str) and answer.strip().lower() in ("true", "yes", "1"))
    if not yes or not _blank(record.get("foundational_id")) or not _blank(record.get("fin")):
        return None
    if "foundational_id" not in record and record.get("internal_record_id"):
        return None
    return say("rule_fayda_missing", label=say.text("has_national_id", "Has a Fayda ID"),
               fayda=say.text("foundational_id", "Fayda ID (FAN)"))


_FIN = re.compile(r"[0-9]{12}")


def fin_problem(record: dict, say) -> str | None:
    """A FIN (the record's fin) that is not 12 digits. The FIN is not shown on any screen,
    so its rule is here rather than on a widget; it is optional."""
    value = record.get("fin")
    if _blank(value) or (isinstance(value, str) and _FIN.fullmatch(value)):
        return None
    return say("rule_fin_format", label=say.text("fin", "FIN"), value=value)


def location_problem(record: dict, say, known: set[str] | None) -> str | None:
    """The kebele id (the lowest level the form picked) that Master Data does not know.

    `known` is the set of Master Data location ids, or None when it could not
    be read.
    """
    value = record.get("geo_lowest_level_value_id")
    if _blank(value) or not known:
        return None
    if str(value).strip() in known:
        return None
    return say("rule_location", label=say.text("farmer_geo_hierarchy", "Location"), value=str(value).strip())


def _client():
    from openg2p_registry_core.helpers.master_data import MasterDataClient

    return MasterDataClient.get_component() or MasterDataClient()


# Master Data is read for a person who is waiting. A read is given a few
# seconds; after the first failure the rest of the call is skipped, and the
# failure is remembered for a minute so the next saves do not each wait.
READ_SECONDS = 3.0
DOWN_SECONDS = 60.0
_down_until = 0.0


def _is_down() -> bool:
    return time.monotonic() < _down_until


def _mark_down(what: str, error) -> None:
    global _down_until
    _down_until = time.monotonic() + DOWN_SECONDS
    _logger.warning("%s skipped: Master Data could not be read in time (%s)", what, error or "timeout")


PAGE_SIZE = 1000


def _list_values(rows) -> dict[str, str] | None:
    """{code: text shown} of a Master Data answer, or None unless every row is a value
    with a code and the answer is not a full page (which may continue on the next)."""
    if not isinstance(rows, list) or not rows or len(rows) >= PAGE_SIZE:
        return None
    found = {}
    for row in rows:
        code = row.get("value_code") if isinstance(row, dict) else None
        if not isinstance(code, str) or not code.strip():
            return None
        found[code] = row.get("value_display") or code
    return found


async def _fetch_lists(attributes, now) -> None:
    for attribute in attributes:
        hit = _cache.get(attribute)
        if hit and now < hit[0]:
            continue
        payload = await _client()._post(
            "/attributes/get_attribute_values", payload={"attribute_id": attribute},
            pagination={"current_page": 1, "page_size": PAGE_SIZE})
        rows = payload.get("attribute_values") if isinstance(payload, dict) else payload
        found = _list_values(rows)
        if found is None:
            # No list is empty on purpose, and a list with a bad row or a full page
            # may be missing values: not a list to check against. Left out, the list
            # stays unchecked (not cached).
            _logger.warning("Choice check: Master Data gave no complete list for %s; left unchecked", attribute)
            continue
        _cache[attribute] = (now + _TTL_SECONDS, found)


async def master_data_lists(attributes) -> dict[str, dict[str, str]]:
    """{list: {code: text shown}} for the lists, from Master Data (cached five
    minutes). Lists that cannot be read are left out."""
    now = time.monotonic()
    if not _is_down():
        try:
            await asyncio.wait_for(_fetch_lists(attributes, now), READ_SECONDS)
        except Exception as error:  # includes the timeout
            _mark_down("Choice check", error)
    return {a: _cache[a][1] for a in attributes if a in _cache and now < _cache[a][0]}


async def known_location_ids() -> set[str] | None:
    """Every location id Master Data holds, or None when it cannot be read."""
    if _is_down():
        return None
    try:
        index = await asyncio.wait_for(_client()._load_geo_index(), READ_SECONDS)
    except Exception as error:
        _mark_down("Location check", error)
        return None
    # Core's index maps each location id to its unit. Anything else, empty, or with
    # one entry that is not an id and a unit, is not a geography to check against.
    if (not isinstance(index, dict) or not index
            or not all(isinstance(unit, str) and unit.strip() and isinstance(entry, dict)
                       for unit, entry in index.items())):
        _logger.warning("Location check: Master Data gave no usable geography; left unchecked")
        return None
    return set(index)


def _wanted(records: list[dict], choices: dict) -> set[str]:
    return {choices[field][0] for record in records for field in choices if not _blank(record.get(field))}


async def _read_master_data(records: list[dict], register: str):
    """One read of what these records' values are checked against: the lists, whether
    the location is checked, the location ids, and whether anything could not be read."""
    wanted = _wanted(records, CHOICES_BY_REGISTER.get(register, {}))
    lists = await master_data_lists(sorted(wanted)) if wanted else {}
    locate = register == "Farmer" and any(not _blank(record.get("geo_lowest_level_value_id")) for record in records)
    known = await known_location_ids() if locate else None
    unchecked = any(name not in lists for name in wanted) or (locate and known is None)
    return lists, locate, known, unchecked


async def stored_value_check(records: list[dict], say, register: str = "Farmer") -> tuple[list[str], bool]:
    """The Master Data values of a register's records that are not on their lists
    (the coded fields and, for the Farmer, the location), and whether any value
    could not be checked because its list or the geography could not be read.

    Both come from one read of Master Data, so what is judged and what counts as
    unchecked always agree. Submit runs this on what was saved, so a value saved
    while Master Data was down is checked before the form goes for approval."""
    choices = CHOICES_BY_REGISTER.get(register, {})
    lists, locate, known, unchecked = await _read_master_data(records, register)
    problems = []
    for record in records:
        problems += choice_problems(record, say, lists, choices)
        if locate:
            problem = location_problem(record, say, known)
            if problem:
                problems.append(problem)
    return problems, unchecked


async def stored_value_problems(records: list[dict], say, register: str = "Farmer") -> list[str]:
    """The values of `stored_value_check` that are not on their lists."""
    return (await stored_value_check(records, say, register))[0]


async def coded_value_problems(records: list[dict], say, register: str = "Farmer") -> list[str]:
    """The problems of a register's records' Master Data values; for the Farmer
    also the location and the Fayda answer; for the Farmer and a household member
    the FIN's format."""
    problems = await stored_value_problems(records, say, register)
    if register == "Farmer":
        problems += [problem for problem in (fayda_problem(record, say) for record in records) if problem]
    if register in ("Farmer", "HouseholdMember"):
        problems += [problem for problem in (fin_problem(record, say) for record in records) if problem]
    return problems


async def master_data_unchecked(records: list[dict], register: str = "Farmer") -> bool:
    """Whether a Master Data value of these records could not be checked
    (`stored_value_check`'s second answer). Submit uses `stored_value_check`
    itself, so it reads Master Data once."""
    return (await _read_master_data(records, register))[3]
