"""OAN fields on the farmer extension's registers, declared once.

The registry platform's rule for a field whose column does not exist is to add
it to the register's model mixin, so the register, history and intake tables all
get it, and to its Pydantic schema, then show it through the section metadata.
The farmer extension is upstream and is not edited, so this package does the
same from outside: models/ appends each column to the three mapped classes, and
schemas/ subclasses the register and intake schemas under their own names,
which is how core finds them. Everything else about a field (label, widget,
validation, dropdown list) is seed metadata.

Every field the previous registries kept (Gen1 g2p_ati and the legacy OAN (Gen1) farmer
registry) has a column here or upstream, so a migration loses nothing; the
README's migration map names the column for each.
"""

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, Numeric, String, Text

# register mnemonic -> {field: (column type, python type)}
OAN_FIELDS: dict[str, dict[str, tuple]] = {
    "Farmer": {
        # Multi-answer source questions use native JSON lists and MultiSelectWidget.
        # Legacy singular columns remain available for existing consumers.
        "income_sources": (JSON, list[str]),
        # An Ethiopian name is the person's, the father's and the grandfather's
        # name, which upstream's first, middle and last name hold in English.
        # The same three names in the farmer's own language (upstream's
        # language_spoken), in its script. Fayda fills them in when that
        # language is Amharic, and local_name_from_fayda then marks them.
        "first_name_local": (String, str),
        "middle_name_local": (String, str),
        "last_name_local": (String, str),
        "local_name_from_fayda": (Boolean, bool),
        # The same three names in Amharic, whatever the farmer's own language
        # is (the ODK form's first_name_amharic, father_name_amharic and
        # grandfather_name_amharic). Optional.
        "first_name_amharic": (String, str),
        "father_name_amharic": (String, str),
        "grandfather_name_amharic": (String, str),
        # The farmer agreed to their data being collected and used for the
        # registration (the ODK form's consent_form, whose one answer is
        # "agree").
        "consent_form": (Boolean, bool),
        # The woreda and kebele typed by the enumerator when the ODK form's
        # list did not have them (its other_woreda and other_kebele), kept as
        # text beside the location chosen from Master Data. Optional.
        "other_woreda": (String, str),
        "other_kebele": (String, str),
        # The farmer's email address, typed in one box; derived.sync_email keeps
        # upstream's emails list (what notifications and Fayda read) in step.
        "email": (String, str),
        # Productive Safety Net Programme beneficiary.
        "is_psnp_user": (Boolean, bool),
        # The family the farmer reported (Gen 1's size_of_family and the three
        # counts); the household's own counts are derived from its people.
        "family_size": (Integer, int),
        "family_male_members": (Integer, int),
        "family_female_members": (Integer, int),
        "family_children": (Integer, int),
        # The ODK form's other farmer questions: whether the farmer knows their exact date of birth
        # (No: the age is asked instead), and the commodities produced in the past two years and the
        # livestock types owned (Master Data CROP_COMMODITY and LIVESTOCK_TYPE codes).
        "knows_exact_birth_date": (Boolean, bool),
        "commodities_past_two_years": (JSON, list[str]),
        "livestock_types_owned": (JSON, list[str]),
        # A farmer who is not the head: how they are related to them (RELATIONSHIP_TO_HEAD).
        "relationship_to_head": (String, str),
        # Ethiopian calendar twin of birth_date, derived from it.
        "birth_date_ec": (String, str),
        # A second, local or community language (LANGUAGE list).
        "local_language": (String, str),
        # The ODK form's two language questions: the mother tongue (LANGUAGE
        # list; language_spoken is the Local Language the names are written
        # in, else this), and the language typed when either answer is
        # "Other". Shown only when filled.
        "mother_tongue": (String, str),
        "other_language": (String, str),  # other mother tongue, typed
        "other_local_language": (String, str),  # other local language, typed
        "is_household_head": (Boolean, bool),
        # Identifiers, as attributes of the farmer (OpenG2P's advice for the
        # migration): the Fayda FIN is upstream's foundational_id; the Fayda
        # registration id (RID) until a FIN is issued; the ODK Farmer ID; and
        # the Pula (Mavuno) ID, for a later Pula update to the same farmer.
        "rid": (String, str),
        "odk_farmer_id": (String, str),
        # The Member ODK ACK ID of a farmer who was also listed as another farmer's household member;
        # the data import sends it on the farmer. A household member row keeps its own odk_member_id.
        "odk_member_id": (String, str),
        "pula_id": (String, str),
        # The identifier the farmer had in an earlier system, carried over by the
        # migration; shown read-only in the data migration section (register-metadata/g2p_register_sections.sql).
        "legacy_id": (String, str),
        # The PSUT identifier the farmer had in Gen 1 (an ID type there), free
        # text of at most 100 characters, entered by staff. Optional.
        "psut": (String(100), str),
        # Who collected the record, where and when: taken from the submission
        # and the enumerator's device, never typed on the form.
        "enumerator_name": (String, str),
        "enumerator_user_id": (String, str),
        "data_collection_date": (Date, date),
        "enumerator_latitude": (Numeric(10, 7), float),
        "enumerator_longitude": (Numeric(10, 7), float),
        "enumerator_altitude": (Numeric(10, 2), float),
        "enumerator_accuracy": (Numeric(10, 2), float),
        # The accuracy, in metres, of the farmer's map pin (latitude, longitude and
        # altitude are upstream's), as the ODK form's GPS reading gives it.
        "accuracy": (Numeric(10, 2), float),
        # Derived from the farmer's active lands, in hectares rounded to 6 decimals
        # (the farmer list shows the stored value as it is). Floats, like the land
        # sizes they add up: a fixed numeric refused large sizes from earlier systems.
        "total_land_area": (Float, float),
        "total_land_owned_area": (Float, float),
        "total_land_rent_area": (Float, float),
        "total_land_crop_sharing_area": (Float, float),
        "land_ownership": (String, str),  # owner, tenant or hybrid
        # Derived for the farmer list: the number of active land parcels, and the
        # primary entry of phone_numbers.
        "total_plots": (Integer, int),
        "primary_phone_number": (String, str),
        # Names of the units in geo_code_hierarchy_json, for lists and search.
        "region_name": (String, str),
        "zone_name": (String, str),
        "woreda_name": (String, str),
        "kebele_name": (String, str),
        # Asked by the previous registry.
        "has_national_id": (Boolean, bool),
        "is_farmer": (Boolean, bool),
        "farming_type": (String, str),  # FARMING_TYPE list
        # Kept from the previous registries, not asked on the form: the father's
        # own name (the legacy registry kept it apart from the farmer's middle name), where the
        # record came from, the ODK submission, the duplicate flag and the
        # record's workflow state there.
        "father_first_name": (String, str),
        "father_middle_name": (String, str),
        "father_last_name": (String, str),
        "import_source": (String, str),
        "odk_instance_id": (String, str),
        "is_duplicated": (Boolean, bool),
        "legacy_state": (String, str),
        # Data migration related fields: set by the data migration and the integrations,
        # never by staff; shown read-only in their own section (register-metadata/g2p_register_sections.sql).
        # NRLAIS orphan flag of the parcel's first right holder (rights[0].party.isorphan),
        # set by the Land API service on an intake lookup; kept as the old Odoo registry
        # had it, not checked against the farmer.
        "is_orphan": (Boolean, bool),
        # The Fayda ID's check by the Fayda connector, as the previous registry kept it on
        # the ID (g2p.reg.id): validated (its fayda_processed, shown as "Fayda Validated"),
        # the connector's response (PROCESSED, REJECTED, NO_STATUS, FAILED) and the ID's
        # status (valid or invalid).
        "fayda_validated": (Boolean, bool),
        "fayda_response": (String, str),
        "foundational_id_status": (String, str),
        # The Fayda ID's expiry date, as the previous registry had it.
        "foundational_id_expiry_date": (Date, date),
        # The Fayda FIN (12 digits). The Fayda ID (foundational_id) takes the FAN only;
        # the FIN is kept here, set by the migration and the channels (ODK, file import,
        # partners), never typed by staff and not shown on any screen. Optional; the
        # server checks it is 12 digits (coded_values.fin_problem).
        "fin": (String, str),
        # The farmer's Farmer ID in the previous registry (Gen1 res.partner.farmer_id), kept
        # as it was for reference: the Gen2 Farmer ID (functional_record_id) starts from it
        # but is the registry's to issue. Set by the migration, shown read-only in the data
        # migration section (register-metadata/g2p_register_sections.sql).
        "legacy_farmer_id": (String, str),
        # Each Fayda identifier's status, description and expiry date, as the previous
        # registry kept them on the ID (g2p.reg.id: status, description, expiry_date): the
        # FAN's status and expiry date are above. Set by the migration and the integrations,
        # never by staff: the FAN's and the RID's are shown read-only in National ID Information
        # (register-metadata/g2p_register_sections.sql); the FIN's are hidden, like the FIN itself.
        "foundational_id_description": (Text, str),
        "fin_status": (String, str),
        "fin_description": (Text, str),
        "fin_expiry_date": (Date, date),
        "fin_validated": (Boolean, bool),
        "fin_response": (String, str),
        "rid_status": (String, str),
        "rid_description": (Text, str),
        "rid_expiry_date": (Date, date),
        "rid_validated": (Boolean, bool),
        "rid_response": (String, str),
        # The source databases the record was imported or enriched from (Gen1's "Source
        # DBs"). import_source above is how the record came in (ODK, Pula, ...): one value.
        "import_sources": (JSON, list[str]),
        # Where the record's enrichment stands, and why.
        "enrichment_status": (String, str),
        "enrichment_remark": (Text, str),
        # The kind of document uploaded in each documents category; the files
        # are the record's documents (register-metadata/g2p_register_sections.sql).
        "identity_document_type": (String, str),
        "land_document_type": (String, str),
        "farmer_document_type": (String, str),
        "bank_document_type": (String, str),
        "representative_document_type": (String, str),
        "other_document_purpose": (String, str),
        "other_document_name": (String, str),
        # The outcome of the Fayda (eSignet) verification is core's: the
        # G2PRegisterAuthentication mixin on the Farmer model (models/).
    },
    "HouseholdMember": {
        "odk_member_id": (String, str),  # the ODK Member ID, as an attribute
        # The member's Fayda FIN (12 digits): the Fayda ID (foundational_id) takes the
        # FAN only, so a FIN sent by a partner or carried over by the migration is kept
        # here. Optional; not shown on a screen.
        "fin": (String, str),
        "birth_date_ec": (String, str),  # Ethiopian calendar twin of birth_date
        # The member's name in the farmer's language and in Amharic, as the
        # farmer's own (Farmer above), and the age when the birth date is not
        # known. Optional; shown in the members dialog only
        # (register-metadata/g2p_register_sections.sql).
        "first_name_local": (String, str),
        "middle_name_local": (String, str),
        "last_name_local": (String, str),
        "first_name_amharic": (String, str),
        "father_name_amharic": (String, str),
        "grandfather_name_amharic": (String, str),
        "estimated_age": (Integer, int),
        # A member's own land certificate, as the legacy registry kept it.
        "certificate_storage_id": (Text, str),
        "certificate_provided": (Boolean, bool),
    },
    "Household": {
        # The identifier the household had in an earlier system, entered by staff.
        "legacy_id": (String, str),
        "father_included": (Boolean, bool),
        "mother_included": (Boolean, bool),
        "other_farmer_in_household": (Boolean, bool),
    },
    "Land": {
        "land_id": (String, str),  # farmer-assigned or external parcel identifier
        "remark": (Text, str),
        "land_kebele": (String, str),
        "other_land_kebele": (String, str),  # typed when the land's kebele is not in the list (ODK's other_land_kebele)
        # Derived: land_size in hectares (a float, like land_size), and whether a
        # certificate is on file.
        "area_in_hectare": (Float, float),
        "certificate_provided": (Boolean, bool),
        # The land checked against NRLAIS by the Land API service (intake lookup or change
        # request): valid or invalid, empty until checked, and when; always set together.
        # The land service's ledger is the source of truth: this is the copy staff see,
        # read-only in the farmer's data migration related fields (register-metadata/g2p_register_sections.sql).
        "nrlais_status": (String, str),
        "nrlais_checked_at": (DateTime(timezone=True), datetime),
        # What NRLAIS answered for the land (its message on a failure), as the API field mapping keeps it.
        "nrlais_response": (Text, str),
    },
    "Crop": {
        "water_sources": (JSON, list[str]),
        "planted_date_ec": (String, str),  # Ethiopian calendar twin of planted_date
        "is_diseased": (Boolean, bool),
        "disease_type": (JSON, list[str]),  # INFESTATION_AGENT list
    },
    "Livestock": {
        "water_sources": (JSON, list[str]),
        "gender": (String, str),  # attribute lookups
        "body_condition": (String, str),
        "production_type": (String, str),
        "collected_date": (Date, date),
        "collected_date_ec": (String, str),  # Ethiopian calendar twin of collected_date
        "season": (String, str),  # CROP_SEASON list
        "is_diseased": (Boolean, bool),
        "disease_type": (JSON, list[str]),
    },
    "FarmInputs": {
        "water_sources": (JSON, list[str]),
        "livestock_water_sources": (JSON, list[str]),
        "machinery_types": (JSON, list[str]),
        "finance_access_types": (JSON, list[str]),
        # Upstream's water_source is the crops'; the previous registry asked the
        # livestock's too, and the irrigation and machinery used.
        "livestock_water_source": (String, str),  # WATER_SOURCE list
        "irrigation_type": (String, str),  # IRRIGATION_METHOD list
        "machinery_type": (String, str),  # FARM_MACHINERY list
        "finance_access_type": (String, str),
        "amount_fertilizer_utilized": (Numeric(12, 3), float),
        "amount_pesticide_utilized": (Numeric(12, 3), float),
        "amount_insecticide_utilized": (Numeric(12, 3), float),
        "amount_improved_seed_utilized": (Numeric(12, 3), float),
    },
    "FarmerPhone": {
        # Whether the number is the farmer's own phone (yes for a primary or
        # secondary number from ODK, no for an "other" one, someone else's).
        # The farmer's has_personal_phone follows it (derivations.py).
        "is_own_phone": (Boolean, bool),
        # When the number was collected, as the previous registry had it: read-only in
        # the farmer's data migration related fields (register-metadata/g2p_register_sections.sql).
        "date_collected": (Date, date),
    },
    "MembershipDetails": {
        "primary_commodity": (String, str),  # attribute lookup: the cluster's focal commodity
        # Typed when the cooperative is "Other PC" or the union "Other CU" (ODK's other_primary_cooperative, other_coop_union).
        "other_primary_cooperative": (String, str),
        "other_coop_union": (String, str),
    },
}
