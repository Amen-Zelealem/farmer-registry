"""Fayda (NIDP) check of an arriving farmer: the registry asks NIDP's getDataById itself.

Called at the end of the ODK and Pula enrichers, like land_lookup.enrich_lands:
once the intake sections exist, the farmer's Fayda ID (the FAN, else the FIN,
else the RID) is sent to NIDP and the answer is written into the sections
before the intake is saved: the verified details when the answer is complete,
and in every case fayda_validated and fayda_response.

A farmer not verified here (rejected, failed, incomplete, still processing,
duplicate, NIDP down) is saved as entered with fayda_validated false. The
national ID dedup service picks such farmers up from the registry later and
retries them. Only BAD_FORMAT is final: no Fayda ID has that shape.

Off unless OAN_NIDP_LOOKUP_ENABLED is true. Never raises. The call is
blocking; the Celery worker runs the enrichers synchronously, outside any
event loop.

A farmer's Fayda status (STATUS_FIELDS) is written by the registry's NIDP code alone: this
check, fayda_recheck.py and the dedup service's messages (nidp_ingest.py). Anything else that
saves a farmer has it taken out (without_fayda_status): a partner's rows
(g2p_farmer_enricher_services._rows), a staff or file-import save of a form
(G2PFarmerIntakeFormDataService) and a change request not made inside marked("NIDP")
(nidp_ingest.install_status_guard). So a changed FAN, FIN or RID always resets the status
(67_fayda_id_changed.sql), and fayda_recheck.py asks NIDP again.
"""
import asyncio
import logging
import os
import time
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

_logger = logging.getLogger("oan-nidp-lookup")

IDENTITY = "farmer_identity"
PERSONAL = "farmer_personal_details"
# The photo travels in the identity row: the photo is shown in the data migration related fields,
# which are not on the form ingestion saves to (odk/transform.py).
PHOTO = IDENTITY
HOUSEHOLD = "household_information"
MEMBERS = "hh_members"

NAME_FIELDS = ("first_name", "middle_name", "last_name",
               "first_name_local", "middle_name_local", "last_name_local",
               "first_name_amharic", "father_name_amharic", "grandfather_name_amharic")
PERSONAL_FIELDS = (*NAME_FIELDS, "local_name_from_fayda", "gender", "birth_date")
# What the household's own row of the same person also holds.
MEMBER_FIELDS = (*NAME_FIELDS, "gender", "birth_date")
# Only this check sets these; a sender must not claim to be verified.
STATUS_FIELDS = ("fayda_validated", "fayda_response", "enrichment_status", "enrichment_remark",
                 "foundational_id_status", "foundational_id_description", "foundational_id_expiry_date",
                 "fin_status", "fin_description", "fin_expiry_date", "fin_validated", "fin_response",
                 "rid_status", "rid_description", "rid_expiry_date", "rid_validated", "rid_response")
IDENTITY_FIELDS = ("foundational_id", "fin", "has_national_id", *STATUS_FIELDS[:2], *STATUS_FIELDS[4:])


def strip_fayda_status(payload) -> None:
    """Take the Fayda status out of a change request's rows, in place."""
    for row in payload.change_payload or []:
        extra = getattr(row, "__pydantic_extra__", None)
        if extra:
            for key in STATUS_FIELDS:
                extra.pop(key, None)


def without_fayda_status(record: dict) -> dict:
    """record without the Fayda status; the same dict when it has none."""
    if not any(key in record for key in STATUS_FIELDS):
        return record
    return {key: value for key, value in record.items() if key not in STATUS_FIELDS}
# Fayda IDs by length (fields.py): foundational_id holds the FAN only, a FIN is the farmer's fin.
ID_KINDS = {16: "foundational_id", 12: "fin", 29: "rid"}
GENDER_CODES = {"male": "Male", "female": "Female"}  # Master Data GENDER list
# fayda_response when NIDP gave no status of its own.
NIDP_ERROR, BAD_FORMAT = "NIDP_ERROR", "BAD_FORMAT"
# A farmer, registered or pending, already holding a Fayda ID (as form_integrity.check_fayda_id_unique).
HOLDER_SQL = """
    SELECT 'registered' AS kind, f.internal_record_id AS reference
      FROM g2p_register_farmers f
     WHERE REPLACE(f.foundational_id, ' ', '') = :value AND f.record_status <> 'ARCHIVED'
    UNION ALL
    SELECT 'pending', s.submission_id::text
      FROM g2p_intake_form_farmers f
      JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text
     WHERE REPLACE(f.foundational_id, ' ', '') = :value
       AND s.draft_status = 'FINAL' AND s.approval_status = 'PENDING'
     LIMIT 1
"""


class _Unavailable(Exception):
    """NIDP gave no usable answer: down, slow, refused the caller or skipped the ID."""


def _enabled(env: Mapping[str, str]) -> bool:
    return str(env.get("OAN_NIDP_LOOKUP_ENABLED", "")).strip().lower() in ("1", "true", "yes")


def _number(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    try:
        value = float(env.get(name) or default)
    except ValueError:
        value = default
    return max(low, min(value, high))


def _row(sections: dict, name: str) -> dict:
    """The section's one row, added when missing."""
    rows = sections.get(name)
    if not isinstance(rows, list):
        rows = sections[name] = []
    if not rows:
        rows.append({})
    return rows[0]


def _first(sections: Mapping[str, Any], name: str) -> dict:
    rows = sections.get(name)
    return rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}


def _compact(value: Any) -> str:
    return "".join(str(value or "").split())


def _ask(fayda_id: str, env: Mapping[str, str], transport, sleep) -> dict:
    """NIDP's entry for the ID. _Unavailable when there is none after the retries."""
    url = str(env.get("OAN_NIDP_GET_DATA_BY_ID_URL") or "").strip()
    if not url:
        raise _Unavailable("OAN_NIDP_GET_DATA_BY_ID_URL is unset")
    timeout = _number(env, "OAN_NIDP_LOOKUP_TIMEOUT_SECONDS", 8, 1, 30)
    retries = int(_number(env, "OAN_NIDP_LOOKUP_MAX_RETRIES", 3, 0, 5))
    delay = _number(env, "OAN_NIDP_LOOKUP_RETRY_DELAY_SECONDS", 2, 0, 10)
    with httpx.Client(timeout=timeout, transport=transport) as client:
        for attempt in range(retries + 1):
            if attempt:
                sleep(delay)
            body = {"id": env.get("OAN_NIDP_CALLER_ID") or "openg2p",
                    "version": env.get("OAN_NIDP_API_VERSION") or "v1",
                    "requestTime": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "request": [{"id": fayda_id}]}
            try:
                response = client.post(url, json=body)
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                problem = f"HTTP {response.status_code}"
                if response.status_code == 200:
                    return _entry(response.json(), fayda_id)
                if response.status_code != 429 and response.status_code < 500:
                    raise _Unavailable(f"NIDP refused the request ({problem})")
            _logger.warning("NIDP lookup attempt %d of %d failed: %s", attempt + 1, retries + 1, problem)
    raise _Unavailable(f"no answer after {retries + 1} attempts ({problem})")


def _entry(answer: Any, fayda_id: str) -> dict:
    if not isinstance(answer, dict):
        raise _Unavailable("unexpected answer")
    if answer.get("error"):
        # A refused caller or version: the reason is NIDP's, not the farmer's.
        raise _Unavailable(f"NIDP error: {str(answer['error'])[:200]}")
    for entry in answer.get("response") or []:
        if isinstance(entry, dict) and _compact(entry.get("id")) == fayda_id:
            return entry
    raise _Unavailable("no entry for the ID in the answer")


def _localized(values: Any, language: str) -> str:
    for value in values if isinstance(values, list) else []:
        if isinstance(value, dict) and value.get("language") == language:
            return str(value.get("value") or "").strip()
    return ""


def _birth_date(value: Any) -> str:
    try:
        return datetime.strptime(str(value or ""), "%Y/%m/%d").date().isoformat()
    except ValueError:
        return ""


def _read(entry: Mapping[str, Any], checked: str, language: str, today: date) -> tuple[str, dict, Any, str]:
    """(verdict, values, photo, detail) from NIDP's entry, read as the dedup service reads it."""
    status, data = entry.get("status"), entry.get("data")
    detail = str(entry.get("message") or "")[:500]
    kind = ID_KINDS[len(checked)]
    values: dict[str, Any] = {"fayda_validated": False, "fayda_response": status or "NO_STATUS"}

    if status in ("REJECTED", "FAILED", None) or (status == "PROCESSED" and not isinstance(data, dict)):
        values.update({f"{kind}_status": "invalid", f"{kind}_description": detail})
        return "invalid", values, None, detail
    if status != "PROCESSED":  # PROCESSING, or a status this check does not know
        return "pending", values, None, detail

    fan = _compact(data.get("fan"))
    if not (fan.isdigit() and len(fan) == 16):
        detail = "FAN has invalid format - length"
        values.update({f"{kind}_status": "invalid", f"{kind}_description": detail})
        return "invalid", values, None, detail

    english = (_localized(data.get("fullName"), "eng").split() + ["", "", ""])[:3]
    amharic = (_localized(data.get("fullName"), "amh").split() + ["", "", ""])[:3]
    gender = GENDER_CODES.get(_localized(data.get("gender"), "eng").casefold(), "")
    birth_date = _birth_date(data.get("dateOfBirth"))
    photo = str(data.get("photo") or "")
    missing = [name for name, value in (("English names", all(english)), ("Amharic names", all(amharic)),
                                         ("gender", gender), ("birth date", birth_date), ("photo", photo))
               if not value]
    if missing:
        return "incomplete", values, None, "missing " + ", ".join(missing)

    values.update({
        "first_name": english[0], "middle_name": english[1], "last_name": english[2],
        "first_name_amharic": amharic[0], "father_name_amharic": amharic[1],
        "grandfather_name_amharic": amharic[2],
        "gender": gender, "birth_date": birth_date,
        "foundational_id": fan, "has_national_id": True,
        "foundational_id_status": "valid",
        # NIDP gives no expiry; Gen 1 and the dedup service put a year from the check.
        "foundational_id_expiry_date": (today + timedelta(days=365)).isoformat(),
        "fayda_validated": True,
        f"{kind}_status": "valid",
    })
    if detail:
        values[f"{kind}_description"] = detail
    if kind == "fin":
        values["fin"] = checked  # the typed FIN stays the farmer's fin
    if language.strip().casefold() == "amharic":
        values.update({"first_name_local": amharic[0], "middle_name_local": amharic[1],
                       "last_name_local": amharic[2], "local_name_from_fayda": True})
    return "verified", values, {"name": "fayda_photo.jpg", "type": "image/jpeg", "data": photo}, ""


def fayda_id_holder(session) -> Callable[[str], str | None]:
    """'registered:<internal_record_id>' or 'pending:<submission_id>' for a farmer holding a Fayda ID."""
    from sqlalchemy import text

    def held_by(value: str) -> str | None:
        with session.begin_nested():  # a failed query must not end the intake's transaction
            row = session.execute(text(HOLDER_SQL), {"value": value}).first()
        return f"{row.kind}:{row.reference}" if row else None
    return held_by


def _apply(sections: dict, values: Mapping[str, Any], photo: dict | None,
           store: Callable[[dict], str] | None) -> None:
    from openg2p_registry_farmer_extension.register_domain.name_rules import name_issue

    # A name the form would refuse must not stop the farmer: the typed one stays.
    values = {key: value for key, value in values.items()
              if value not in (None, "") and not (key in NAME_FIELDS and name_issue(value))}

    _row(sections, IDENTITY).update({key: values[key] for key in IDENTITY_FIELDS if key in values})
    personal = {key: values[key] for key in PERSONAL_FIELDS if key in values}
    if personal:
        row = _row(sections, PERSONAL)
        row.update(personal)
        _drop_old_age(row, personal)
        if _first(sections, "farmer_household_lookup").get("is_household_head"):
            _update_head(sections, personal)

    if photo and store and not _first(sections, PHOTO).get("record_image_document_id"):
        try:
            _row(sections, PHOTO)["record_image_document_id"] = store(photo)
        except Exception:  # noqa: BLE001 - the details are still worth saving
            _logger.warning("NIDP lookup: the Fayda photo could not be stored", exc_info=True)


def _drop_old_age(row: dict, values: Mapping[str, Any]) -> None:
    # Both were worked out from the typed birth date; the server refuses an age that disagrees.
    if "birth_date" in values:
        row.pop("birth_date_ec", None)
        row.pop("estimated_age", None)


def _update_head(sections: dict, personal: Mapping[str, Any]) -> None:
    """A head is also a member of the new household; keep both rows the same person."""
    members = [row for row in sections.get(MEMBERS) or [] if isinstance(row, dict)]
    heads = [row for row in members if row.get("is_head")]
    if len(heads) != 1:
        return
    heads[0].update({key: personal[key] for key in MEMBER_FIELDS if key in personal})
    _drop_old_age(heads[0], personal)
    household = _first(sections, HOUSEHOLD)
    if "household_head" in household:
        names = (heads[0].get(key) for key in ("first_name", "middle_name", "last_name"))
        household["household_head"] = " ".join(str(name) for name in names if name)
    if "gender" in personal:
        # The server checks these against the members, reading a gender in any letter case or
        # as M / F (codelists.py); Pula sends MALE / FEMALE, Fayda Male / Female.
        for key, gender in (("number_of_male_members", "Male"), ("number_of_female_members", "Female")):
            if key in household:
                household[key] = sum(_sex(row.get("gender")) == gender for row in members)


def _sex(value: Any) -> str:
    return {"MALE": "Male", "M": "Male", "FEMALE": "Female", "F": "Female"}.get(str(value or "").strip().upper(), "")


def _with_own_result(values: Mapping[str, Any], fayda_id: str) -> dict:
    """A FIN's or RID's check is also that ID's own result: fin_ or rid_validated and _response."""
    kind = ID_KINDS.get(len(fayda_id))
    own = {f"{kind}_validated": values.get("fayda_validated"), f"{kind}_response": values.get("fayda_response")}
    return {**values, **own} if kind in ("fin", "rid") else dict(values)


def _check(sections: dict, fayda_id: str, store, held_by, env, transport, sleep, today) -> tuple[str, str]:
    """Ask NIDP and write the answer; (enrichment_status, remark)."""
    unverified = {"fayda_validated": False}
    if not (fayda_id.isdigit() and len(fayda_id) in ID_KINDS):
        _apply(sections, {**unverified, "fayda_response": BAD_FORMAT}, None, None)
        return "FAILED", "Fayda: not a 12, 16 or 29 digit ID"
    try:
        entry = _ask(fayda_id, env, transport, sleep)
    except _Unavailable as error:
        _logger.error("NIDP lookup gave up: %s", error)
        _apply(sections, _with_own_result({**unverified, "fayda_response": NIDP_ERROR}, fayda_id), None, None)
        return "FAILED", f"Fayda: no answer, to be retried ({error})"

    language = str(_first(sections, PERSONAL).get("language_spoken") or "")
    verdict, values, photo, detail = _read(entry, fayda_id, language, today)
    fan = values.get("foundational_id", "")
    if verdict == "verified" and fan != fayda_id and held_by:
        # The FAN a FIN or RID resolves to may already be another farmer's.
        holder = held_by(fan)
        if holder:
            verdict, detail = "duplicate", f"FAN already held by {holder}"
            values, photo = {**unverified, "fayda_response": values["fayda_response"]}, None
    _apply(sections, _with_own_result(values, fayda_id), photo, store)
    if verdict == "verified":
        return "COMPLETED", "Fayda: verified"
    return "FAILED", f"Fayda: {verdict}, to be retried" + (f" ({detail[:200]})" if detail else "")


def enrich_fayda(sections: dict, *, store: Callable[[dict], str] | None = None,
                 held_by: Callable[[str], str | None] | None = None,
                 env: Mapping[str, str] | None = None,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 today: date | None = None) -> dict:
    """Write NIDP's answer for the farmer into the intake sections. Never raises."""
    env = os.environ if env is None else env
    # A sender's own status goes, the check on or off: only NIDP's answer is kept.
    for name in (IDENTITY, PERSONAL):
        for row in sections.get(name) or []:
            if isinstance(row, dict):
                for field in STATUS_FIELDS:
                    row.pop(field, None)
    if not _enabled(env):
        return sections
    try:
        identity = _first(sections, IDENTITY)
        fayda_id = next((compact for key in ("foundational_id", "fin", "rid")
                         if (compact := _compact(identity.get(key)))), "")
        if not fayda_id:
            return sections
        status, remark = "FAILED", "Fayda check failed, to be retried"
        try:
            if _on_event_loop():
                raise RuntimeError("called on a running event loop")
            status, remark = _check(sections, fayda_id, store, held_by, env, transport, sleep,
                                    today or datetime.now(UTC).date())
        except Exception as error:  # noqa: BLE001 - never fail an intake over this check
            # The type only: a message could quote personal details.
            _logger.error("NIDP lookup failed: %s", type(error).__name__)
            _row(sections, IDENTITY).update({"fayda_validated": False, "fayda_response": NIDP_ERROR})
        _row(sections, IDENTITY).update({"enrichment_status": status, "enrichment_remark": remark})
    except Exception as error:  # noqa: BLE001
        _logger.error("NIDP lookup skipped: %s", type(error).__name__)
    return sections


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True
