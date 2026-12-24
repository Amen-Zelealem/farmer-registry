"""ODK source-field contract mapped to the current native Farmer intake schemas.

Pure mapping used by the registered enricher before the native Jinja template.
Unknown codes stay visible to native validation; no plausible demographics or
location codes are invented when a submission omits them.
"""
import json
import logging

# Absolute: tests load this file by path, with no parent package.
from openg2p_registry_farmer_extension.register_domain.codelists import ADDED, RENAMED, current
from openg2p_registry_farmer_extension.register_domain.derived import ingested_email
from openg2p_registry_farmer_extension.register_domain.name_rules import name_problems

_logger = logging.getLogger(__name__)

# The sections ingestion writes, by position (the farmer photo travels in the identity row: it is shown in
# the data migration related fields, which are not on the form ODK saves to).
SECTIONS = ("farmer_household_lookup", "farmer_identity",
    "farmer_personal_details", "farmer_consent", "farmer_phones",
    "farmer_socio_economic_health", "household_information", "hh_members",
    "farmer_location", "farmer_lands", "farmer_crops_intake",
    "farmer_farm_inputs_intake", "farmer_livestock_intake",
    "farmer_membership", "farmer_documents")


def _key(value):
    return str(value or "").strip().upper().replace(" ", "_").replace("-", "_")


def code(value, aliases=None, prefix=""):
    text = _key(value)
    if not text:
        return None
    if aliases and text in aliases:
        return aliases[text]
    return text if not prefix or text.startswith(prefix) else prefix + text


def codes(value, aliases=None, prefix=""):
    """ODK select_multiple is space-separated text; never collapse its answers."""
    if value is None or value == "":
        return None
    values = value if isinstance(value, list) else str(value).split()
    return list(dict.fromkeys(code(item, aliases, prefix) for item in values if item))


def single(values):
    """Compatibility scalar exists only when the answer actually is singular."""
    return values[0] if values and len(values) == 1 else None


def boolean(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if str(value).strip().lower() in ("yes", "true", "1"):
        return True
    if str(value).strip().lower() in ("no", "false", "0"):
        return False
    raise ValueError("ODK yes/no answer: expected yes or no")


def day(value):
    return str(value).split("T")[0] if value else None


def number(value):
    return float(value) if value not in (None, "") else None


def rows(value):
    return value if isinstance(value, list) else []


def clean(record):
    return {k: v for k, v in record.items() if v is not None and v != ""}


def mds(list_id, extra=None):
    """ODK answer -> Master Data code for one list (the ETH-OAN pack's codes).

    Every code the list renamed is read by its old spelling (the v4 form offered
    those) and its new one (the v2/v3 forms' names are the new codes), and every
    code it added by its own; extra adds ODK spellings that are no code. An
    answer the table does not know stays upper case, for native validation.
    """
    table = {}
    for old, new in RENAMED.get(list_id, {}).items():
        table[_key(old)] = table[_key(new)] = new
    for new in ADDED.get(list_id, ()):
        table[_key(new)] = new
    table.update(extra or {})
    return table


# Gen1 has Malt Barley twice (malt_barley and the primary commodity malt); the pack has one value, malt_barley.
CROPS = mds("CROP_COMMODITY", {"BREAD_WHEAT": "CROP_BREAD_WHEAT", "FALSE_BANANA": "enset",
    "UNKNOWN": "CROP_OTHER", "MALT": "malt_barley"})
LANGUAGES = mds("LANGUAGE")
WATER = mds("WATER_SOURCE")
MACHINERY = mds("FARM_MACHINERY", {"COMBINE": "combine_harvester", "THRESHER": "multi_crop_trasher",
    "ROW_PLANTER": "planter"})
INCOME = mds("SOURCE_OF_INCOME", {"CROP_PRODUCTION": "crop", "LIVESTOCK_PRODUCTION": "livestock"})
# The v2/v3 forms' Wife and Husband are the pack's "Wife - Head" and "Husband - Head".
RELATIONSHIP = mds("RELATIONSHIP_TO_HEAD", {"WIFE": "Wife - Head", "HUSBAND": "Husband - Head"})
GENDER = mds("GENDER", {"M": "Male", "F": "Female"})
EDUCATION = mds("EDUCATION_LEVEL")
FARMING = mds("FARMING_TYPE")
MARITAL = mds("MARITAL_STATUS")
ROLES = mds("FARMER_CLUSTER_ROLE")
LAND_OWNERSHIP = mds("LAND_OWNERSHIP_TYPE")
LIVESTOCK = mds("LIVESTOCK_TYPE")
FINANCE = mds("FINANCE_ACCESS_TYPE")
HEAD = RENAMED["RELATIONSHIP_TO_HEAD"]["SELF"]
MALE, FEMALE = RENAMED["GENDER"]["MALE"], RENAMED["GENDER"]["FEMALE"]


# The "Other" unit Master Data has under every zone and every woreda (openg2p-data ETH-OAN): <parent><suffix>.
OTHER_UNIT = {"woreda": "_OTHER_WOREDA", "kebele": "_OTHER_KEBELE"}


def location(locale, gps):
    hierarchy = []
    for level in ("region", "zone", "woreda", "kebele"):
        # The Gen 1 form's own answer is the Master Data unit id. A woreda or kebele answered "other" (the name
        # is typed in other_woreda / other_kebele) is the "Other" unit under the unit picked above it; under an
        # "Other" woreda the only kebele is its "Other". A region or zone "other" has no unit: the path ends.
        value = str(locale.get(level) or "").strip()
        parent = hierarchy[-1]["level_value_id"] if hierarchy else ""
        if level in OTHER_UNIT and value and (is_other(value) or parent.endswith(OTHER_UNIT["woreda"])):
            if not parent:
                break
            hierarchy.append({"level_mnemonic": level.upper(), "level_value_id": parent + OTHER_UNIT[level],
                "level_value_mnemonic": "Other"})
            continue
        if is_other(value):
            break
        value = value or locale.get(level + "_code")
        if value:
            hierarchy.append({"level_mnemonic": level.upper(), "level_value_id": str(value),
                "level_value_mnemonic": locale.get(level + "_name") or str(value)})
    record = {}
    if hierarchy:
        record.update(geo_lowest_level_value_id=hierarchy[-1]["level_value_id"],
            geo_code_hierarchy_json=json.dumps({"hierarchy": hierarchy}, ensure_ascii=False))
    # A code Master Data does not hold is refused at Submit (coded_values).
    if isinstance(gps, dict):
        coords = gps.get("coordinates") or []
        values = [coords[1] if len(coords)>1 else None, coords[0] if coords else None,
            coords[2] if len(coords)>2 else None, (gps.get("properties") or {}).get("accuracy")]
    else:
        values = str(gps or "").split()
    record.update({field: number(value) for field, value in zip(
        ("latitude", "longitude", "altitude", "accuracy"), values) if value not in (None, "")})
    return record


def three_names(value):
    """A name written on one line: the first word, the father's, the rest the grandfather's."""
    parts = str(value or "").split()
    return (parts[0] if parts else None, parts[1] if len(parts) > 1 else None,
            " ".join(parts[2:]) or None)


def whole_number(value):
    """An age as typed in ODK ("35", "35.0"); anything else is left out."""
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def is_other(value):
    return str(value or "").strip().lower() == "other"


def land_kebele(land):
    """The land's kebele; "other" leaves it empty and keeps the typed name in other_land_kebele."""
    kebele = land.get("land_kebele")
    if is_other(kebele):
        return {"land_kebele": None, "other_land_kebele": str(land.get("other_land_kebele") or "").strip() or None}
    return {"land_kebele": kebele}


def intake_sections(d):
    basic = d.get("basic_info") or {}
    personal = basic.get("personal_info") or d.get("personal_info") or d.get("farmer_information") or {}
    locale = basic.get("locale_info") or d.get("locale_info") or {}
    questions = d.get("household_questions") or {}
    socio = d.get("socio_economic_data") or {}
    national = d.get("national_id_section") or d.get("identification") or {}
    membership = d.get("membership") or {}
    survey = d.get("survey_metadata") or {}
    system = d.get("__system") or {}
    is_head = boolean(questions.get("household_head"))
    household_id = d.get("matched_household_id")
    first = personal.get("first_name_english") or personal.get("first_name")
    middle = personal.get("father_name_english") or personal.get("middle_name")
    last = personal.get("grandfather_name_english") or personal.get("last_name")
    full_name = " ".join(str(x).strip() for x in (first,middle,last) if x)
    gender = code(personal.get("gender"), GENDER)
    # The Fayda ID takes the FAN (16 digits); a FIN (12 digits) is the farmer's fin. Any
    # other value stays the Fayda ID, so the form's rule reports it rather than losing it.
    ids = ["".join(str(national.get(k) or "").split()) for k in ("national_fan", "national_fin", "national_uid")]
    fan = next((v for v in ids if len(v) == 16), None)
    fin = next((v for v in ids if len(v) == 12), None)
    fayda = fan or next((v for v in ids if v and len(v) != 12), None)
    # Partners search the IDs exactly (the partner API's UIN and RID types), so both are kept without spaces.
    rid = "".join(str(national.get("national_rid") or "").split()) or None
    reference = d.get("farmer_reference_id_section") or d.get("farmer_reference_id") or {}
    reference = reference.get("farmer_reference_id") if isinstance(reference, dict) else reference
    # The consent question's one choice is "agree"; it is left out when unanswered.
    consent = (d.get("consent_form_section") or {}).get("consent_form") or d.get("consent_form")
    consent = True if str(consent or "").strip().lower() == "agree" else boolean(consent)
    output = {key: [] for key in SECTIONS}
    output[SECTIONS[3]] = [clean({"consent_form":consent})]
    # A farmer joining a registered head's household, or another farmer of a head's submission,
    # says how they are related to the head.
    relationship_to_head = current("RELATIONSHIP_TO_HEAD",
        code(questions.get("relationship_with_head"), RELATIONSHIP), code(personal.get("gender"), GENDER)) \
        if is_head is False and (household_id or questions.get("relationship_with_head")) else None
    output[SECTIONS[0]] = [clean({"is_household_head":is_head,"link_internal_record_id":household_id,
        "relationship_to_head":relationship_to_head})]
    output[SECTIONS[1]] = [clean({"foundational_id":fayda,"fin":fin,"rid":rid,
        "odk_farmer_id":reference,"has_national_id":boolean(national.get("national_id")),
        "import_source":"ODK", "odk_instance_id":(d.get("meta") or {}).get("instanceID") or d.get("__id"),
        "enumerator_name":survey.get("enumerator_name") or system.get("submitterName"),
        "enumerator_user_id":str(survey.get("enumerator_id") or system.get("submitterId") or ""),
        "data_collection_date":day(survey.get("survey_start") or system.get("submissionDate"))})]
    # The farmer's language is the one the column 2 names are written in: ODK
    # asks them in the Local Language, else the mother tongue.
    language = code(locale.get("local_language") or locale.get("language"), LANGUAGES)
    # Each ODK name set to its own column: English (column 1), the local
    # language's *_other (column 2) and Amharic (column 3). Nothing is copied
    # between them.
    names = {"first_name":first,"middle_name":middle,"last_name":last,
        "first_name_local":personal.get("first_name_other"),
        "middle_name_local":personal.get("father_name_other"),
        "last_name_local":personal.get("grandfather_name_other"),
        "first_name_amharic":personal.get("first_name_amharic"),
        "father_name_amharic":personal.get("father_name_amharic"),
        "grandfather_name_amharic":personal.get("grandfather_name_amharic")}
    if problems := name_problems(names):
        raise ValueError("ODK name: " + "; ".join(problems))
    # The email is optional: a bad address is left out, never the section.
    email = ingested_email(personal.get("email"))
    if personal.get("email") and not email:
        _logger.warning("ODK email left out: not an email address")
    # One personal information section: the names, the language and the
    # personal details travel in a single row.
    output[SECTIONS[2]] = [clean({"first_name":first,"middle_name":middle,"last_name":last,
        "first_name_local":personal.get("first_name_other"),
        "middle_name_local":personal.get("father_name_other"),
        "last_name_local":personal.get("grandfather_name_other"),
        "first_name_amharic":personal.get("first_name_amharic"),
        "father_name_amharic":personal.get("father_name_amharic"),
        "grandfather_name_amharic":personal.get("grandfather_name_amharic"),
        "language_spoken":language,"local_language":code(locale.get("local_language"), LANGUAGES),
        "mother_tongue":code(locale.get("language"), LANGUAGES),
        "other_language":str(locale.get("other_language") or "").strip() or None,
        "other_local_language":str(locale.get("other_local_language") or "").strip() or None,
        "gender":gender,"birth_date":day(personal.get("date_of_birth")),
        "birth_date_ec":day(personal.get("date_of_birth_ec")),"estimated_age":personal.get("age"),
        "knows_exact_birth_date":boolean(personal.get("know_birth_date")),
        "marital_status":code(socio.get("marital_status"), MARITAL),"has_personal_phone":boolean(personal.get("has_personal_phone") or personal.get("phone_number")),
        "farming_type":code(personal.get("farming_type"), FARMING),
        "email":email,"emails":[{"address":email,"is_primary":True}] if email else None})]
    photo = (d.get("farmer_photo_section") or {}).get("farmer_photo") or personal.get("farmer_photo") or d.get("farmer_photo")
    if photo:
        output[SECTIONS[1]][0]["record_image_document_id"] = photo
    # Master Data PHONE_NUMBER_TYPE codes.
    for key, kind in (("primary_phone_number","primary"),("secondary_phone_number","secondary"),("other_phone_number","other")):
        phone = str(personal.get(key) or "").strip().replace(" ", "").replace("-", "")
        if phone.startswith("+251"):
            phone = phone[4:]
        elif phone.startswith("251"):
            phone = phone[3:]
        if phone:
            output[SECTIONS[4]].append({"phone_number":phone,"phone_type":kind,"country_code":"ET","is_primary":kind=="primary",
                "is_own_phone":kind!="other"})
    # A farmer who gave only a secondary or other number still has a primary one:
    # the farmer's own phone list marks its first number primary (derivations.py).
    if output[SECTIONS[4]] and not any(p["is_primary"] for p in output[SECTIONS[4]]):
        output[SECTIONS[4]][0]["is_primary"] = True
    # Gen 1 marks every farmer it imports as a farmer; the form shows the farming type only then.
    output[SECTIONS[5]] = [clean({"is_farmer":True,
        "education_level":code(socio.get("education_level"),EDUCATION),
        "income_sources":codes(socio.get("income_source"),INCOME),
        "source_of_income":single(codes(socio.get("income_source"),INCOME)),
        "source_of_income_other":socio.get("other_income_source"),
        # Each farmer answers for their own family, as Gen 1 keeps it.
        "family_size":whole_number(socio.get("size_of_family")),
        "family_male_members":whole_number(socio.get("number_of_males_in_family")),
        "family_female_members":whole_number(socio.get("number_of_females_in_family")),
        "family_children":whole_number(socio.get("number_of_children_in_family")),
        "commodities_past_two_years":codes(socio.get("crop_name"),CROPS,"CROP_"),
        "livestock_types_owned":codes(socio.get("animal"),LIVESTOCK,"LSTK_"),
        "is_psnp_user":boolean(questions.get("is_psnp_user")),"disabled":boolean(personal.get("disability")),
        "disability_type":code(personal.get("disability_type")),"disability_severity":code(personal.get("disability_severity"))})]
    members = []
    if not household_id:
        if is_head:
            members.append(clean({"first_name":first,"middle_name":middle,"last_name":last,"gender":gender,
                **{key: names.get(key) for key in ("first_name_local","middle_name_local","last_name_local",
                    "first_name_amharic","father_name_amharic","grandfather_name_amharic")},
                "estimated_age":whole_number(personal.get("age")),
                "birth_date":day(personal.get("date_of_birth")),"is_head":True,"relationship_to_the_head":HEAD}))
        raw_members = rows((d.get("other_hh_members") or {}).get("other_hh_members_repeat")) + \
            rows((d.get("other_farmers_in_hh") or {}).get("other_farmers_repeat")) + rows(d.get("other_farmers_repeat"))
        for member in raw_members:
            mp = (member.get("hh_member_basic_info") or {}).get("hh_member_personal_info") or {}
            parts = str(member.get("other_member_name_english") or member.get("name") or "").split()
            # A member who is not a farmer has each name on one line; a farmer
            # member has the three names asked apart.
            amharic = three_names(member.get("other_member_name_amharic"))
            local = three_names(member.get("other_member_name_other"))
            row = clean({"first_name":mp.get("hh_member_first_name_english") or (parts[0] if parts else None),
                "middle_name":mp.get("hh_member_father_name_english") or (parts[1] if len(parts)>1 else None),
                "last_name":mp.get("hh_member_grandfather_name_english") or (" ".join(parts[2:]) if len(parts)>2 else None),
                "first_name_local":mp.get("hh_member_first_name_other") or local[0],
                "middle_name_local":mp.get("hh_member_father_name_other") or local[1],
                "last_name_local":mp.get("hh_member_grandfather_name_other") or local[2],
                "first_name_amharic":mp.get("hh_member_first_name_amharic") or amharic[0],
                "father_name_amharic":mp.get("hh_member_father_name_amharic") or amharic[1],
                "grandfather_name_amharic":mp.get("hh_member_grandfather_name_amharic") or amharic[2],
                "estimated_age":whole_number(mp.get("hh_member_age") or mp.get("hh_member_calculated_dob_age")
                    or member.get("member_age")),
                "gender":code(member.get("member_gender") or mp.get("hh_member_gender"), GENDER),
                "birth_date":day(member.get("member_dob") or mp.get("hh_member_date_of_birth")),
                "is_head":boolean(member.get("is_head")) or False,
                # The v4 form's Spouse and Child are recorded by gender (Wife - Head, Son, ...).
                "relationship_to_the_head":current("RELATIONSHIP_TO_HEAD",
                    code(member.get("household_relationship") or mp.get("hh_member_relationship"),RELATIONSHIP),
                    code(member.get("member_gender") or mp.get("hh_member_gender"), GENDER)),
                "odk_member_id":member.get("member_reference_id") or (member.get("hh_member_reference_id_section") or {}).get("hh_memeber_farmer_reference_id"),
                "certificate_storage_id":member.get("hh_member_land_certificate") or next((land.get("hh_member_land_certificate") for land in rows((member.get("hh_member_land_info") or {}).get("hh_member_land_info_repeat")) if land.get("hh_member_land_certificate")), None)})
            # A blank entry of the list is not a member.
            if any(value not in (None, False) for value in row.values()):
                members.append(row)
        # A registered farmer the head named by their ODK Farmer ID (enricher.py).
        registered = d.get("registered_member")
        relationship = current("RELATIONSHIP_TO_HEAD",
            code(questions.get("relationship_to_head"), RELATIONSHIP),
            code((registered or {}).get("gender"), GENDER))
        if is_head and registered and relationship:
            members.append(clean({**registered, "is_head":False, "relationship_to_the_head":relationship}))
        if members:
            heads = [m for m in members if m.get("is_head")]
            head_name = full_name if is_head else " ".join(str(heads[0].get(k) or "") for k in ("first_name","middle_name","last_name")).strip() if heads else questions.get("household_head_name")
            # The family counts are kept as answered. The server refuses a count
            # smaller than the members listed, so those are counted instead.
            size = max(whole_number(socio.get("size_of_family")) or 0, len(members))
            listed = {gender: sum(m.get("gender")==gender for m in members) for gender in (MALE, FEMALE)}
            answered = {MALE: whole_number(socio.get("number_of_males_in_family")),
                        FEMALE: whole_number(socio.get("number_of_females_in_family"))}
            if any(answered[g] is None or answered[g] < listed[g] for g in listed):
                answered = listed
            children = whole_number(socio.get("number_of_children_in_family"))
            if children is not None and not 0 <= children <= size:
                children = None
            output[SECTIONS[6]] = [clean({"household_head":head_name,"size_of_group":size,
                "number_of_children":children,
                "number_of_male_members":answered[MALE],
                "number_of_female_members":answered[FEMALE],
                "other_land_owner":any((m.get("hh_member_land_info") or {}).get("hh_member_land_info_repeat") for m in raw_members),
                "other_farmer_in_household":boolean(((d.get("other_farmers_in_hh") or {}).get("other_farmers_in_hh_section") or d.get("other_farmers_in_hh") or {}).get("additional_farmers")),
                "father_included":boolean(questions.get("father_included")),"mother_included":boolean(questions.get("mother_included"))})]
    output[SECTIONS[7]] = members
    gps = d.get("farmer_location") or d.get("location") or {}
    # The woreda and kebele typed when the form's list did not have them, kept as text.
    output[SECTIONS[8]] = [location(locale, gps.get("location") if isinstance(gps,dict) else gps)
        | clean({"other_woreda":locale.get("other_woreda"),"other_kebele":locale.get("other_kebele")})]
    lands = rows((d.get("land_info") or {}).get("land_info_repeat")) or rows(d.get("land_info_repeat"))
    for land in lands:
        output[SECTIONS[9]].append(clean({"internal_record_id":land.get("oan_land_id"),"land_id":land.get("land_id"),
            "land_ownership_type":code(land.get("land_ownership"), LAND_OWNERSHIP),"land_size":number(land.get("total_land_area") or land.get("land_area")),
            "unit":code(land.get("land_unit") or "HECTARE"),"certificate_storage_id":land.get("land_certificate"),
            **land_kebele(land),"farming_type":code(land.get("farming_type") or personal.get("farming_type"),
                FARMING)}))
    crop_rows = list(rows((d.get("crop_information") or {}).get("crop_repeat")) or rows(d.get("crop_repeat")))
    animal_rows = list(rows((d.get("livestock_info") or {}).get("livestock_repeat")) or rows(d.get("livestock_repeat")))
    # The actual ATI form asks these in root sibling groups. Keep one input
    # row for those answers. These rows belong to the farmer (their master
    # register is Farmer): the form's land answers (crop_land_id,
    # livestock_land_id, farm_input_land_id) are not recorded for now.
    root_inputs = dict(d.get("agricultural_input") or {})
    root_inputs.update(d.get("access_to_resource") or {})
    root_inputs.update(d.get("access_to_finance") or {})
    for group, field in (("crop_information", "crop_water_source"), ("livestock_info", "livestock_water_source")):
        if (d.get(group) or {}).get(field) is not None:
            root_inputs[field] = d[group][field]
    input_rows = [root_inputs] if root_inputs else []
    for land in lands:
        crop_rows += list(rows((land.get("crop_information") or {}).get("crop_repeat")))
        animal_rows += list(rows((land.get("livestock_info") or {}).get("livestock_repeat")))
        item = dict(land.get("agricultural_input") or {})
        item.update(land.get("access_to_resource") or {})
        item.update(land.get("access_to_finance") or {})
        for group, field in (("crop_information", "crop_water_source"), ("livestock_info", "livestock_water_source")):
            if (land.get(group) or {}).get(field) is not None:
                item[field] = land[group][field]
        if item:
            input_rows.append(item)
    for crop in crop_rows:
        output[SECTIONS[10]].append(clean({"commodity":code(crop.get("crop_name_rep") or crop.get("crop_name"),CROPS,"CROP_"),
            "planted_date":day(crop.get("crop_date")),"season":code(crop.get("crop_season"),prefix="SEASON_"),
            "water_sources":codes(crop.get("crop_water_source"),WATER)}))
    for farm_inputs in input_rows:
        record = {}
        for kind in ("fertilizer","pesticide","insecticide","improved_seed"):
            used = boolean(farm_inputs.get(kind+"_use") or farm_inputs.get(kind+"_utilized"))
            record[kind+"_use"] = used
            if used:
                record["amount_"+kind+"_utilized"] = number(farm_inputs.get(kind+"_amount"))
        record.update(water_sources=codes(farm_inputs.get("crop_water_source") or farm_inputs.get("water_source"),WATER),
            water_source=single(codes(farm_inputs.get("crop_water_source") or farm_inputs.get("water_source"),WATER)),
            livestock_water_sources=codes(farm_inputs.get("livestock_water_source"),WATER),
            livestock_water_source=single(codes(farm_inputs.get("livestock_water_source"),WATER)),
            access_to_machinery=boolean(farm_inputs.get("machinery_use") or farm_inputs.get("machinery_access") or farm_inputs.get("access_to_machinery")),
            machinery_types=codes(farm_inputs.get("machinery_type") or farm_inputs.get("type_of_machinery"),MACHINERY),
            machinery_type=single(codes(farm_inputs.get("machinery_type") or farm_inputs.get("type_of_machinery"),MACHINERY)),
            access_to_finance=boolean(farm_inputs.get("access_to_finance") or farm_inputs.get("finance_access")),finance_access_types=codes(farm_inputs.get("finance_access_type") or farm_inputs.get("finance"),FINANCE),
            finance_access_type=single(codes(farm_inputs.get("finance_access_type") or farm_inputs.get("finance"),FINANCE)),
            irrigation_type=code(farm_inputs.get("irrigation_type")))
        output[SECTIONS[11]].extend([clean(record)] if clean(record) else [])
    for animal in animal_rows:
        output[SECTIONS[12]].append(clean({"livestock_type":code(animal.get("animal_rep") or animal.get("animal"),LIVESTOCK,"LSTK_"),
            "head_count":int(animal["num_animals"]) if animal.get("num_animals") not in (None,"") else None,
            "water_sources":codes(animal.get("livestock_water_source"),WATER),
            "livestock_system":code(animal.get("livestock_system")),"gender":code(animal.get("gender")),
            "season":code(animal.get("season"),prefix="SEASON_"),"collected_date":day(animal.get("collected_date")),
            "body_condition":code(animal.get("body_condition")),"production_type":code(animal.get("production_type"))}))
    primary = membership.get("name_of_primary_cooperative")
    union = membership.get("name_of_coop_union") or membership.get("name_of_union")
    other_primary, other_union = is_other(primary), is_other(union)
    output[SECTIONS[13]] = [clean({"is_primary_cooperative_member":boolean(membership.get("primary_cooperative")),
        # Master Data codes; ODK's "other" is Master Data's "Other PC" / "Other CU", with the typed name beside it.
        "primary_cooperative_name":"Other PC" if other_primary else primary,
        "other_primary_cooperative":membership.get("other_primary_cooperative") if other_primary else None,
        "is_cooperative_union_member":boolean(membership.get("coop_union")),
        "cooperative_union_name":"Other CU" if other_union else union,
        "other_coop_union":membership.get("other_coop_union") if other_union else None,
        "is_farmer_cluster_member":boolean(membership.get("farmer_cluster")),"farmer_cluster_role":code(membership.get("farmer_role"),ROLES),
        "primary_commodity":code(membership.get("primary_commodity"),CROPS,"CROP_")})]
    doc = national.get("identity_document") or national.get("identity_document_image")
    doc_type = code(national.get("identity_document_type"))
    output[SECTIONS[14]] = [clean({"identity_document_type":doc_type})]
    if doc:
        output[SECTIONS[14]][0]["oan_documents"] = {SECTIONS[14]:{"identity_document_1":doc}}
    return output
