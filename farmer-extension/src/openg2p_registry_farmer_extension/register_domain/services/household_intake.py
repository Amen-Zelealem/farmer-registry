"""The household on a farmer's intake form, checked when the form is finalized.

A new farmer's household is either one already registered, picked in the
household lookup (the farmer's link_internal_record_id), or a new one, entered
in the household sections of the same form; the household is then created with
the farmer on approval. The per-section hooks only see the section being saved,
so the whole form is checked at finalize, the way the farmer extension checks a
household's own intake form (household_submission_validation): exactly one of
the two, and a new household's members by the farmer extension's roster rules.

A household's head is the household's own attribute, so a farmer form never
changes a registered household: answering Yes to Household Head is accepted
only when that household already names the farmer as its head and no other
farmer of it is its head. Otherwise the message says which change request to
raise first. Nothing reaches a register without its own approval.
"""

from .g2p_intake_form_data_service_farmer import G2PFarmerIntakeFormDataService
from openg2p_registry_farmer_extension.register_domain.services.domain_validation_utils import (
    as_bool,
    is_blank,
    validation_error,
)
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from sqlalchemy import select

from .direct_approval import DirectApprovalClosed
from .review_reason import reason_to_return
from .required_fields import RequiredFieldsMixin, held_back, hold_back, refused_fields, unattended
from .salvage import salvage
from .upstream_messages import MDS_UNAVAILABLE, reword

FARMER_REGISTER_MNEMONIC = "Farmer"
# Written by ingestion only (save_intake_form_submission).
PROVENANCE_FIELDS = frozenset({"import_source", "odk_instance_id"})
# The errors a rule raises for an answer (validation_error, core's parent link).
_REFUSALS = {G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1], G2PRegistryErrorCodes.INVALID_REQUEST.value[1]}

MESSAGES = {
    "household_both": (
        "Household: an existing household is picked in the household lookup and a new household is "
        "entered as well. Keep one: clear the household lookup to register the new household, or clear "
        "the household information and members to join the picked one."
    ),
    "household_none": (
        "Household: none is given. Pick the farmer's household in the household lookup, or enter a new "
        "household in the household information and members."
    ),
    "member_head_not_farmer": (
        "Household members: {member} is marked as the head, but the farmer answered Yes to Household Head, "
        "so the head of the household is {farmer}. Mark only {farmer} as the head"
    ),
    "member_head_farmer_said_no": (
        "Household members: {farmer} is marked as the head, but the farmer answered No to Household Head. "
        "Mark the actual head of the household, or answer Yes to Household Head"
    ),
}


def _say(messages: dict, key: str) -> str:
    return messages.get(key) or MESSAGES[key]


def _get(row, key: str):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def already_submitted(submission) -> str | None:
    """The refusal of a second Submit: the form is final and its approval
    request was started on the first one (a double click, or Submit pressed
    again after a slow answer). Finalizing again would start a second
    approval request for the same form.

    One sentence without '; ': refusals that list several problems join them
    with '; ', and the staff UI counts the parts (serverNotice.ts)."""
    if str(getattr(submission, "draft_status", "") or "").upper() != "FINAL":
        return None
    when = getattr(submission, "finalized_at", None)
    on = f" on {when:%d %b %Y}" if hasattr(when, "strftime") else ""
    status = str(getattr(submission, "approval_status", "") or "PENDING").upper()
    if status == "PENDING":
        return f"This form was already submitted{on} and is waiting for approval."
    return f"This form was already submitted{on} and was {status.lower()}."


def _same_name(a, b) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def farmer_name(farmer) -> str:
    return " ".join(
        str(_get(farmer, key)).strip() for key in ("first_name", "middle_name", "last_name")
        if not is_blank(_get(farmer, key))
    )


def household_head_problems(name: str, household, other_heads: list[str]) -> list[str]:
    """A farmer answered Yes to Household Head for a registered household."""
    number = _get(household, "functional_record_id") or "the picked household"
    head = _get(household, "household_head")
    problems = []
    if not _same_name(head, name):
        problems.append(
            f"Household Head: the farmer is marked as the head of {number}, whose registered head is "
            f"{head or 'not set'}. A household's head changes only through a change request on that household: "
            f"raise one on its Household Information making {name or 'this farmer'} the head, and submit this "
            "again once it is approved. Or answer No to Household Head"
        )
    problems.extend(
        f"Household Head: {other} is already the head of {number}. Raise a change request on {other}'s record "
        "answering No to Household Head, and submit this again once it is approved. Or answer No to Household Head"
        for other in other_heads
    )
    return problems


def new_household_head_problems(farmers: list, household) -> list[str]:
    """The head of a household entered on the form, set from the farmer who is
    its head, so the approver sees the household as it will be registered."""
    heads = [f for f in farmers if as_bool(_get(f, "is_household_head"))]
    if household is None or not heads:
        return []
    name = farmer_name(heads[0])
    typed = _get(household, "household_head")
    if is_blank(typed):
        if isinstance(household, dict):
            household["household_head"] = name
        else:
            household.household_head = name
        return []
    if _same_name(typed, name):
        return []
    return [(
        f"Household Head: the farmer is marked as the head, and the household information names {typed} as "
        f"its head. Enter {name or 'the farmer'} as the household's head, or answer No to Household Head"
    )]


async def registered_household_head_problems(session, farmer, household_id, name: str) -> list[str]:
    from openg2p_registry_extensions.register_domain.models import (
        G2PRegisterFarmer,
        G2PRegisterHousehold,
    )

    household = await session.get(G2PRegisterHousehold, household_id) if household_id else None
    if household is None:
        return []
    others = (await session.execute(
        select(G2PRegisterFarmer.record_name).where(
            G2PRegisterFarmer.link_internal_record_id == household_id,
            G2PRegisterFarmer.internal_record_id != str(_get(farmer, "internal_record_id") or ""),
            G2PRegisterFarmer.is_household_head.is_(True),
            G2PRegisterFarmer.record_status == "ACTIVE",
        )
    )).scalars().all()
    return household_head_problems(name, household, [o or "another farmer" for o in others])


_PERSON_FIELDS = ("first_name", "middle_name", "last_name", "birth_date", "is_head", "record_status")


def member_head_problems(farmers: list, members: list, messages: dict | None = None) -> list[str]:
    """The head marked in a new household's members agrees with the farmer's
    Household Head answer.

    The farmer is listed among the members too, and a member row is the farmer
    when its first name, last name and birth date equal the farmer's (the key
    household_roster_head uses to count the head once). Answered Yes: no other
    member may be marked as the head. Answered No: the farmer's own row may not
    be. A farmer without all three of those values is not compared.
    """
    from openg2p_registry_farmer_extension.household_roster_head import person_key

    messages = messages or {}
    farmer = farmers[0] if farmers else None
    farmer_key = person_key({k: _get(farmer, k) for k in _PERSON_FIELDS}) if farmer is not None else None
    if farmer_key is None:
        return []
    name = farmer_name(farmer)
    is_farmer_head = as_bool(_get(farmer, "is_household_head"))
    problems = []
    for member in members:
        row = {k: _get(member, k) for k in _PERSON_FIELDS}
        if str(row.get("record_status") or "ACTIVE").upper() != "ACTIVE" or not as_bool(row.get("is_head")):
            continue
        is_farmer = person_key(row) == farmer_key
        if is_farmer_head and not is_farmer:
            problems.append(_say(messages, "member_head_not_farmer")
                            .replace("{member}", farmer_name(row) or "another member").replace("{farmer}", name))
        elif not is_farmer_head and is_farmer:
            problems.append(_say(messages, "member_head_farmer_said_no").replace("{farmer}", name))
    return problems


def check_farmer_household(farmers: list, household, members: list, messages: dict | None = None) -> None:
    """A household is optional for a farmer, as in Gen1; two are refused.

    Gen1 saves an individual with no household, and applies no roster rule
    (head, relationships, male and female counts) to one entered on the web. Only a
    contradiction is refused: an existing household picked in the lookup and a new
    one entered as well.

    `farmers`, `household` and `members` may be ORM rows or plain dicts.
    Raises the platform validation error.
    """
    messages = messages or {}
    if household is None:
        return
    new_id = _get(household, "internal_record_id")
    picked = [
        link for link in (_get(farmer, "link_internal_record_id") for farmer in farmers)
        if not is_blank(link) and link != new_id
    ]
    if picked:
        validation_error(_say(messages, "household_both"))


def picks_link(schema, register_id: str) -> bool:
    """Whether a section lets the officer pick this register's parent: a lookup
    widget writing `<register_id>.link_internal_record_id`."""
    from .form_integrity import _widgets

    target = f"{register_id}.link_internal_record_id"
    for widget in _widgets(schema or {}):
        path = widget.get("widget-data-path")
        if widget.get("widget") in ("register-lookup", "parent-lookup") and target in (
                path.values() if isinstance(path, dict) else [path]):
            return True
    return False


def removes_link(payload) -> bool:
    """Whether a section payload clears the parent link: a record sends
    link_internal_record_id, blank."""
    return any(isinstance(record, dict) and "link_internal_record_id" in record
               and is_blank(record.get("link_internal_record_id")) for record in payload or [])


async def clear_link(register_id: str, submission_id, session) -> None:
    """Drop the parent link on the submission's rows of one register."""
    from .form_integrity import intake_rows

    for row in await intake_rows(register_id, str(submission_id), session):
        if not is_blank(getattr(row, "link_internal_record_id", None)):
            row.link_internal_record_id = None
    await session.flush()


class _Undo(Exception):
    """Takes a trial save back (salvage.py)."""


class HouseholdCheckedIntakeFormDataService(DirectApprovalClosed, RequiredFieldsMixin, G2PFarmerIntakeFormDataService):
    """The farmer extension's intake service, with the farmer household check
    and the required fields of every registry's form (required_fields.py, ahead
    of the platform's service so its save check runs before the platform's; the
    approval guard stays first, test_direct_approval.py)."""

    async def save_intake_form_submission(self, *args, section_payload, **kwargs):
        """The staff portal's save. Where a record came from is ingestion's to
        write (it saves with its own session): no section shows these fields, so
        a change request refuses them, and this save drops them."""
        rows = [{key: value for key, value in (row or {}).items() if key not in PROVENANCE_FIELDS}
                for row in section_payload or []]
        return await super().save_intake_form_submission(*args, section_payload=rows, **kwargs)

    async def finalize_submission_with_session(self, submission_id: str, session, *args, **kwargs):
        submission = await self._get_submission_or_error(submission_id, session)
        refusal = already_submitted(submission)
        if refusal:
            validation_error(refusal)
        register_definition = await self._get_register_definition(submission.register_id, session)
        from ...ingestion_pipeline import PULA_ACTOR
        from ...ingestion_pipeline.actor import ingest_active

        # No user and no token: the ingestion worker (ODK, partners).
        worker = not args and kwargs.get("bearer_token") is None
        refused = held_back(submission.submission_id)
        problems = await self.required_problems_for(submission, session)
        if worker or ingest_active():
            # Left as a draft with the reason, for staff to complete and
            # submit; failing the task would only retry the same form, and
            # the ingest's error is seen by no one who can fix it.
            if refused or problems:
                return await self.route_to_review(submission, refused + problems, session, refused=bool(refused))
            try:
                await self.refuse_unsubmittable(submission, register_definition, problems, session)
            except G2PRegistryException as error:
                return await self.route_to_review(submission, [error.message or str(error)], session, refused=True)
            if getattr(submission, "created_by", None) == PULA_ACTOR:
                # Pula intakes are never submitted by the worker: they stay
                # drafts until staff check and submit them.
                return submission
        else:
            await self.refuse_unsubmittable(submission, register_definition, problems, session)
        if worker:
            # The ingestion worker finalizes without a user; its own client
            # token starts the approval workflow (ingestion_pipeline/worker_token.py).
            from ...ingestion_pipeline.worker_token import service_token

            token = await service_token()
            if token:
                kwargs["bearer_token"] = token
        return await super().finalize_submission_with_session(submission_id, session, *args, **kwargs)

    def _build_submission_response_payload(self, submission, section_payloads, record_name):
        payload = super()._build_submission_response_payload(submission, section_payloads, record_name)
        if "remarks" in type(payload).model_fields:
            payload.remarks = reason_to_return(submission)
        return payload

    async def refuse_unsubmittable(self, submission, register_definition, problems: list[str], session) -> None:
        """Raise what Submit refuses a form for: the required fields of every
        section, and for a farmer the Fayda ID and household checks."""
        if getattr(register_definition, "register_mnemonic", None) == FARMER_REGISTER_MNEMONIC:
            await check_farmer_submission(
                submission.submission_id, session, submission=submission, required=problems)
        elif problems:
            validation_error("; ".join(problems))

    async def validate_submission_for_approval_with_session(self, submission_id: str, session):
        """Validate says what Submit will say: the platform's row and link
        checks, then the same form checks Submit runs (finalize_submission_with_session),
        so a draft is not reported valid and then refused. The platform's
        link messages are said in plain words (upstream_messages)."""
        from openg2p_registry_core.schemas.intake_form import IntakeSubmissionValidationIssue
        from .migration_form import MIGRATION_FORM_ID, on_migration_form

        submission = await self._get_submission_or_error(submission_id, session)
        relaxed = on_migration_form.set(str(getattr(submission, "form_id", None)) == MIGRATION_FORM_ID)
        try:
            result = await super().validate_submission_for_approval_with_session(submission_id, session)
            messages = await self._messages()
            for issue in result.issues:
                issue.message = reword(issue.message, messages)
            register_definition = await self._get_register_definition(submission.register_id, session)
            try:
                await self.refuse_unsubmittable(
                    submission, register_definition, await self.required_problems_for(submission, session), session)
            except G2PRegistryException as error:
                result.issues.append(IntakeSubmissionValidationIssue(
                    code="SUBMISSION_INCOMPLETE", message=error.message or str(error)))
            result.is_valid = not result.issues
            return result
        finally:
            on_migration_form.reset(relaxed)

    # The ingestion worker creates ODK intakes as "system"; record the ODK
    # collector instead (ingestion_pipeline/actor.py). Every other caller is unchanged.
    async def create_submission_with_session(self, *args, **kwargs):
        if "created_by" in kwargs:
            from ...ingestion_pipeline.actor import ingest_actor

            kwargs["created_by"] = await ingest_actor(kwargs.get("session"), kwargs["created_by"])
        return await super().create_submission_with_session(*args, **kwargs)

    async def save_intake_form_submission_with_session(
        self, submission_id, section_id, section_payload, section_register_id,
        form_id, register_id, created_by, session, documents=None,
    ):
        from copy import deepcopy

        from openg2p_registry_core.schemas.file_payload import DocumentAttachment

        from ...ingestion_pipeline.actor import PLATFORM_ACTOR, ingest_active, ingest_actor

        # What the worker saves is checked whole at finalize (required_fields.py).
        worker_save = created_by == PLATFORM_ACTOR or ingest_active()
        created_by = await ingest_actor(session, created_by)
        section = await self._get_section_or_error(section_id, session)
        payload = deepcopy(section_payload)
        attachments = {}
        for record in payload:
            # Native worker merges root-register sections; metadata for other
            # sections may therefore travel with this row. Bind only this
            # section's documents, never erase/attach another section's files.
            scoped = record.pop("oan_documents", {})
            for label, document_id in scoped.get(section.section_mnemonic, {}).items():
                attachments[label] = document_id
        if attachments:
            documents = list(documents or []) + [DocumentAttachment(document_id=document_id, label=label)
                for label, document_id in attachments.items()]
        if worker_save and submission_id:
            dropped = refused_fields(submission_id, section_register_id)
            for record in payload:
                for field in dropped:
                    record.pop(field, None)
        from .intake_context import current_intake
        from .migration_form import MIGRATION_FORM_ID, on_migration_form

        # Core keeps a chosen parent link when a save sends it blank (its
        # resolve_link_internal_record_id: "a blank or omitted link keeps a
        # link the user already chose"). In a section where the officer picks
        # the link, a blank one means the household was removed, so the stored
        # link is dropped before core's save: core then resolves and checks the
        # section without it, and the head answer in the same save is checked
        # against no household rather than the removed one.
        unlink = removes_link(payload) and picks_link(getattr(section, "section_ui_schema", None),
                                                      section_register_id)
        platform_save = super().save_intake_form_submission_with_session
        token = current_intake.set((session, submission_id))
        relaxed = on_migration_form.set(str(form_id) == MIGRATION_FORM_ID)
        gate = unattended.set(worker_save)
        try:
            if not (worker_save and submission_id):
                if unlink and submission_id:
                    await clear_link(section_register_id, submission_id, session)
                return await super().save_intake_form_submission_with_session(
                    submission_id, section_id, payload, section_register_id, form_id,
                    register_id, created_by, session, documents=documents)
            # A rule can refuse a row after earlier rows of the section were
            # added (core's parent-link check): the savepoint takes the whole
            # section back, so a refused section leaves nothing behind.
            async with session.begin_nested():
                if unlink:
                    await clear_link(section_register_id, submission_id, session)
                return await super().save_intake_form_submission_with_session(
                    submission_id, section_id, payload, section_register_id, form_id,
                    register_id, created_by, session, documents=documents)
        except G2PRegistryException:
            # Core's raw parent-link text (an unknown household) said plainly.
            from . import _reworded

            try:
                async with _reworded(await self._messages()):
                    raise
            except G2PRegistryException as plain:
                # An ingested answer a rule refuses (a validation or parent-link
                # error, never a lookup or database failure the task retries):
                # the section is not saved and the reason goes in the draft's
                # remarks at finalize.
                from .form_integrity import section_fields

                if not (worker_save and submission_id and plain.code in _REFUSALS
                        and hold_back(submission_id, plain.message or str(plain))):
                    raise

                async def save(rows):
                    if unlink:
                        await clear_link(section_register_id, submission_id, session)
                    return await platform_save(
                        submission_id, section_id, deepcopy(rows), section_register_id, form_id,
                        register_id, created_by, session, documents=documents)

                async def attempt(rows):
                    try:
                        async with session.begin_nested():
                            await save(rows)
                            raise _Undo  # a trial leaves nothing behind
                    except _Undo:
                        return True
                    except G2PRegistryException as refusal:
                        if refusal.code not in _REFUSALS:
                            raise
                        return False

                own = section_fields(getattr(section, "section_ui_schema", None), section_register_id)
                kept, dropped = await salvage(payload, attempt)
                hold_back(submission_id, plain.message or str(plain), section_register_id, dropped & own)
                if not kept:
                    return await self._get_submission_or_error(submission_id, session)
                async with session.begin_nested():
                    return await save(kept)
        finally:
            current_intake.reset(token)
            on_migration_form.reset(relaxed)
            unattended.reset(gate)

async def _form_master_data(session, submission_id, farmer, members, say) -> tuple[bool, list[str]]:
    """The form's stored Master Data values (the farmer, the members and the
    land, crop, livestock and membership rows), checked again at Submit: whether
    any could not be checked because Master Data could not be read, and the
    values that are not on their lists. A section saved while Master Data was
    down skipped its check, so the save's check is not relied on."""
    from openg2p_registry_extensions.register_domain import models

    from .coded_values import (
        CHOICES_BY_REGISTER,
        stored_value_check,
    )
    from .form_integrity import _plain

    held = {"Farmer": [farmer], "HouseholdMember": members}
    unchecked, problems = False, []
    for register in CHOICES_BY_REGISTER:
        rows = held.get(register)
        if rows is None:
            cls = getattr(models, f"G2PIntakeForm{register}")
            result = await session.execute(select(cls).where(cls.submission_id == str(submission_id)))
            rows = list(result.scalars().all())
        if not rows:
            continue
        plain = [_plain(row) for row in rows]
        # One read per register: its problems and whether it could be checked agree.
        wrong, unread = await stored_value_check(plain, say, register)
        problems += wrong
        unchecked = unchecked or unread
    return unchecked, list(dict.fromkeys(problems))


async def check_farmer_submission(submission_id: str, session, submission=None, required=None) -> None:
    # Lazy: the models import the services package when they load.
    from openg2p_registry_extensions.register_domain.models import (
        G2PIntakeFormFarmer,
        G2PIntakeFormHousehold,
        G2PIntakeFormHouseholdMember,
    )

    from . import _load, _reworded

    async def rows(cls):
        result = await session.execute(select(cls).where(cls.submission_id == str(submission_id)))
        return list(result.scalars().all())

    farmers = await rows(G2PIntakeFormFarmer)
    households = await rows(G2PIntakeFormHousehold)
    members = await rows(G2PIntakeFormHouseholdMember)
    _, _, messages = await _load()
    if submission is not None:
        # Every section of the form, then the Fayda ID and the Fayda
        # registration ID (RID) against other farmers (form_integrity.py), in
        # one message.
        from .form_integrity import check_fayda_id_unique, check_form_complete, check_rid_unique
        from .widget_rules import _Say

        farmer = farmers[0] if farmers else None
        problems = list(required) if required is not None else await check_form_complete(submission, session, messages)
        if farmer is not None:
            label = _Say(messages).label("foundational_id", "foundational_id")
            held = await check_fayda_id_unique(farmer, label, session, messages, submission_id=submission_id)
            if held:
                problems.append(held)
            held = await check_rid_unique(farmer, _Say(messages).label("fayda_rid", "rid"), session, messages,
                                          submission_id=submission_id)
            if held:
                problems.append(held)
            # A save goes through when Master Data cannot be read (coded_values);
            # Submit does not: it checks the stored values again, so no form reaches
            # approval with a code that is not on its list or that was never checked.
            unchecked, wrong = await _form_master_data(session, submission_id, farmer, members, _Say(messages))
            problems.extend(wrong)
            if unchecked:
                problems.append(_Say(messages).text("upstream_mds_unavailable", MDS_UNAVAILABLE))
        if farmer is not None and households:
            # The head ticked among a new household's members agrees with the
            # farmer's Household Head answer.
            problems.extend(member_head_problems(farmers, members, messages))
        if farmer is not None and as_bool(farmer.is_household_head):
            household = households[0] if households else None
            if household is not None and farmer.link_internal_record_id in (None, "", household.internal_record_id):
                problems.extend(new_household_head_problems(farmers, household))
            else:
                problems.extend(await registered_household_head_problems(
                    session, farmer, farmer.link_internal_record_id, farmer_name(farmer)))
        # The household too, so one refusal names every missing item.
        try:
            async with _reworded(messages):
                check_farmer_household(farmers, households[0] if households else None, members, messages)
        except G2PRegistryException as error:
            if error.code != G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1] or not error.message:
                raise
            problems.append(error.message)
        if problems:
            validation_error("; ".join(problems))
        return
    async with _reworded(messages):
        check_farmer_household(farmers, households[0] if households else None, members, messages)


def install_farmer_household_check() -> HouseholdCheckedIntakeFormDataService:
    """Put the household-checked intake service ahead of every other one: get_component()
    returns the first registered instance (the farmer extension does the same)."""
    from openg2p_fastapi_common.context import component_registry
    from openg2p_registry_core.services.intake_form_data_service import (
        G2PIntakeFormDataService,
    )

    current = G2PIntakeFormDataService.get_component()
    if isinstance(current, HouseholdCheckedIntakeFormDataService):
        return current
    service = HouseholdCheckedIntakeFormDataService()
    component_registry.remove(service)
    first = next((i for i, c in enumerate(component_registry) if isinstance(c, G2PIntakeFormDataService)),
                 len(component_registry))
    component_registry.insert(first, service)
    return service
