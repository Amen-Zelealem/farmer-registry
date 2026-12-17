"""The ODK form's additional farmers, each as a submission of their own.

The form asks another farmer of the household the same questions as the main
farmer, under "hh_member_" names. Each one is turned into the main farmer's
shape, so it goes through the same transform and rules and becomes a farmer
record. They stay listed as a member on the head's submission as well.
"""

# The form spells two of its names "hh_memeber_".
_PREFIXES = ("hh_member_", "hh_memeber_")


def _plain(value):
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if not isinstance(value, dict) or value.get("__type") == "File":
        return value
    result = {}
    for key, item in value.items():
        for prefix in _PREFIXES:
            key = key.removeprefix(prefix)
        result[key] = _plain(item)
    return result


def _farmer(submission, member, number):
    main = (submission.get("meta") or {}).get("instanceID") or submission.get("__id")
    basic = member.get("basic_info") or {}
    personal = dict(basic.get("personal_info") or {})
    asked = basic.get("locale_info") or {}
    # The form copies the head's region, zone, woreda and kebele to the member;
    # the languages are asked again.
    locale = dict((submission.get("basic_info") or {}).get("locale_info") or {})
    for key in ("language", "local_language", "other_language", "other_local_language"):
        locale.pop(key, None)
    locale.update({key: asked[key] for key in ("language", "local_language") if asked.get(key)})
    socio = member.get("socio_economic_data") or {}
    crops = dict(member.get("crop_information") or {})
    if "crop_details" in crops:
        crops["crop_repeat"] = crops.pop("crop_details")
    return {
        "meta": {"instanceID": f"{main}#farmer-{number}"},
        # The form asks the consent once, at its start, for everyone it registers.
        **{key: submission[key] for key in ("survey_metadata", "__system", "consent_form_section") if key in submission},
        "basic_info": {"personal_info": personal, "locale_info": locale},
        "household_questions": {"household_head": "no", "is_psnp_user": socio.get("is_psnp_user"),
                                "relationship_with_head": personal.get("relationship")},
        "socio_economic_data": socio,
        "national_id_section": member.get("national_id_section") or {},
        "farmer_reference_id_section": member.get("reference_id_section") or {},
        "membership": member.get("membership") or {},
        "land_info": member.get("land_info") or {},
        "crop_information": crops,
        "livestock_info": member.get("livestock_info") or {},
        **{key: member.get(key) or {}
           for key in ("agricultural_input", "access_to_resource", "access_to_finance")},
    }


def claims_to_be_additional(payload) -> bool:
    """A sent submission naming itself as an additional farmer of another: the
    registry alone makes those ids (_farmer), after the signature is checked."""
    # Every level of wrapping: the enricher unwraps a "payload" of its own.
    while isinstance(payload, dict):
        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        if any("#farmer-" in str(value or "") for value in (meta.get("instanceID"), payload.get("__id"))):
            return True
        payload = payload.get("payload")
    return False


def additional_farmers(submission) -> list[dict]:
    """The submission's additional farmers; none unless the form said yes."""
    group = submission.get("other_farmers_in_hh") or {}
    section = group.get("other_farmers_in_hh_section") or group
    if str(section.get("other_farmer_information") or "").strip().lower() != "yes":
        return []
    repeat = group.get("other_farmers_repeat")
    rows = repeat if isinstance(repeat, list) else []
    return [_farmer(submission, _plain(row), number) for number, row in enumerate(rows, 1)]
