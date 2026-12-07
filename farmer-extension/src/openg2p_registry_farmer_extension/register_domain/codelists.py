"""Master Data codes the Farmer registry stores, and the codes they replaced.

The ETH-OAN pack renamed these lists' codes to the Gen1 codes (openg2p-data
scripts/packs/sources/gen1_alignment/crosswalk.csv, rows with both an old and a new
code). Everything the registry writes or compares uses the new codes; RENAMED is
what still reads the old ones: the stored-data migration
(meta_data/site-configuration/94_codelist_codes.sql) and inputs that may still
carry them (ODK submissions, files, DCI). A test checks the migration against
this table.
"""

RENAMED: dict[str, dict[str, str]] = {
    "CROP_COMMODITY": {
        "CROP_MAIZE": "maize",
        "CROP_TEFF": "teff",
        "CROP_MALT_BARLEY": "malt_barley",
        "CROP_BARLEY": "food_barley",
        "CROP_SORGHUM": "sorghum",
        "CROP_RICE": "rice",
        "CROP_FINGER_MILLET": "finger_millet",
        "CROP_FABA_BEAN": "faba_bean",
        "CROP_FIELD_PEA": "field_pea",
        "CROP_HARICOT_BEAN": "haricot_bean",
        "CROP_SOYBEAN": "soybean",
        "CROP_CHICKPEA": "chickpea",
        "CROP_LENTIL": "lentil",
        "CROP_NOUG": "nug",
        "CROP_SESAME": "sesame",
        "CROP_AVOCADO": "avocado",
        "CROP_BANANA": "banana",
        "CROP_MANGO": "mango",
        "CROP_PAPAYA": "papaya",
        "CROP_PINEAPPLE": "pineapple",
        "CROP_TOMATO": "tomato",
        "CROP_ONION": "onion",
        "CROP_CABBAGE": "cabbage",
        "CROP_CARROT": "carrot",
        "CROP_GARLIC": "garlic",
        "CROP_SHALLOT": "shallot",
        "CROP_PEPPER": "pepper",
        "CROP_POTATO": "potato",
        "CROP_SWEET_POTATO": "sweet_potato",
        "CROP_ENSET": "enset",
        "CROP_TARO": "taro",
        "CROP_YAM": "yam",
        "CROP_CASSAVA": "cassava",
        "CROP_COFFEE": "coffee",
        "CROP_GINGER": "ginger",
        "CROP_TURMERIC": "turmeric",
        "CROP_CARDAMOM": "cardamom",
        "CROP_KORARIMA": "korerima",
        "CROP_FENUGREEK": "fenugreek",
        "CROP_BLACK_PEPPER": "black_pepper",
        "CROP_SUNFLOWER": "sunflower",
    },
    "EDUCATION_LEVEL": {
        "ILLITERATE": "illiterate",
        "CAN_READ_AND_WRITE": "read_write",
        "BASIC": "basic",
        "INTERMEDIARY": "intermediary",
        "HIGHER_EDUCATION": "higher_education",
    },
    "FARMER_CLUSTER_ROLE": {
        "LEAD": "lead",
        "DEPUTY": "deputy",
        "SECRETARY": "secretary",
        "ACCOUNTANT": "accountant",
        "MEMBER": "member",
    },
    "FARMING_TYPE": {
        "CROP": "crop_farming",
        "LIVESTOCK": "livestock_farming",
        "MIXED": "mixed_farming",
    },
    "FARM_MACHINERY": {
        "MACH_TRACTOR": "tractor",
        "MACH_COMBINE": "combine_harvester",
        "MACH_ROW_PLANTER": "planter",
        "MACH_THRESHER": "multi_crop_trasher",
    },
    "FINANCE_ACCESS_TYPE": {
        "LOAN": "loan",
        "INSURANCE": "insurance",
        "SAVING": "saving",
        "DIGITAL_BANKING": "digital_banking",
    },
    "GENDER": {
        "MALE": "Male",
        "FEMALE": "Female",
    },
    "LAND_OWNERSHIP_TYPE": {
        "OWNER": "owner",
        "TENANT": "tenant",
        "CROP_SHARE": "crop_share",
    },
    "LANGUAGE": {
        "AMHARIC": "Amharic",
        "AFAAN_OROMO": "Afaan Oromoo",
        "TIGRINYA": "Tigrinya",
        "SIDAAMU_AFOO": "Sidamo",
        "AFAR": "Afar",
        "SOMALI": "Somali",
        "GURAGIGNA": "Gurage",
        "WOLAYTTA": "Wolaytta",
        "HADIYYISA": "Hadiyya",
        "GEDEO": "Gedeo",
        "GAMO": "Gamo",
        "SILTE": "Silte",
        "KAFI_NOONOO": "Kafa",
        "OTHER": "Other",
    },
    "LIVESTOCK_DISEASE": {
        "LIVESTOCK_DISEASE_FMD": "fmd",
        "LIVESTOCK_DISEASE_CBPP": "cbpp",
        "LIVESTOCK_DISEASE_LSD": "lsd",
        "LIVESTOCK_DISEASE_ANTHRAX": "anthrax",
        "LIVESTOCK_DISEASE_BLACKLEG": "blackleg",
        "LIVESTOCK_DISEASE_BOVINE_TB": "bovine_tuberculosis",
        "LIVESTOCK_DISEASE_MASTITIS": "mastitis",
        "LIVESTOCK_DISEASE_INTERNAL_PARASITES": "endoparasitosis",
        "LIVESTOCK_DISEASE_EXTERNAL_PARASITES": "ectoparasitosis",
        "LIVESTOCK_DISEASE_PPR": "ppr",
        "LIVESTOCK_DISEASE_SHEEP_GOAT_POX": "sgp",
        "LIVESTOCK_DISEASE_CCPP": "ccpp",
        "LIVESTOCK_DISEASE_FOOT_ROT": "foot_rot",
        "LIVESTOCK_DISEASE_BRUCELLOSIS": "brucellosis",
        "LIVESTOCK_DISEASE_TRYPANOSOMIASIS": "trypanosomiasis",
        "LIVESTOCK_DISEASE_CAMEL_POX": "camel_pox",
        "LIVESTOCK_DISEASE_AFRICAN_HORSE_SICKNESS": "african_horse_sickness",
    },
    "LIVESTOCK_TYPE": {
        "LSTK_CATTLE": "cattle",
        "LSTK_CAMEL": "camel",
        "LSTK_SHEEP": "sheep",
        "LSTK_GOAT": "goat",
        "LSTK_CHICKEN": "chicken",
        "LSTK_DONKEY": "donkey",
        "LSTK_HORSE": "horse",
        "LSTK_MULE": "mule",
    },
    "MARITAL_STATUS": {
        "SINGLE": "single",
        "MARRIED": "married",
        "DIVORCED": "divorced",
        "WIDOWED": "widowed",
    },
    "PHONE_NUMBER_TYPE": {
        "PRIMARY": "primary",
        "SECONDARY": "secondary",
        "OTHER": "other",
    },
    "RELATIONSHIP_TO_HEAD": {
        "SELF": "Head",
        "OTHER_RELATIVE": "Other",
    },
    "SOURCE_OF_INCOME": {
        "SOI_CROP_PRODUCTION": "crop",
        "SOI_LIVESTOCK_PRODUCTION": "livestock",
        "SOI_GOVERNMENT_NGO_SUPPORT": "gov_ngo",
        "SOI_OTHERS": "other",
    },
    "WATER_SOURCE": {
        "WS_RAINFED": "rainfall",
        "WS_IRRIGATION_GROUND": "irrigation_ground",
        "WS_IRRIGATION_SURFACE": "irrigation_surface",
        "WS_WELL_GROUND": "well_water",
        "WS_WATER_HARVESTING": "water_harvesting",
        "WS_SURFACE_WATER": "surface_water",
    },
    "DISABILITY_STATUS": {
        "YES": "yes",
        "NO": "no",
    },
}

# Codes the pack added to these lists, with no code before them.
ADDED: dict[str, tuple[str, ...]] = {
    "CROP_COMMODITY": ("wheat", "tea", "cumin",),
    "FARM_MACHINERY": ("other", "harvester", "combiner", "maize_sheller", "rice_polisher",),
    "LAND_OWNERSHIP_TYPE": ("hybrid",),
    "LIVESTOCK_DISEASE": ("bovine_pasteurellosis", "heart_water", "orf", "ovine_pasteurellosis", "fasciolosis", "camel_mange", "strangles", "epizootic_lymphangitis", "colic", "glanders",),
    "RELATIONSHIP_TO_HEAD": ("Wife - Head", "Husband - Head", "Son", "Daughter",),
    "SOURCE_OF_INCOME": ("shop",),
}

# Codes the pack removed whose Gen1 value depends on the member's gender: the
# pack offers no Spouse or Child, Gen1 records Wife - Head / Husband - Head and
# Son / Daughter. list -> old code -> gender code -> new code. A member with no
# gender keeps the old code (the Submit check then asks for it).
BY_GENDER: dict[str, dict[str, dict[str, str]]] = {
    "RELATIONSHIP_TO_HEAD": {
        "SPOUSE": {"Male": "Husband - Head", "Female": "Wife - Head"},
        "CHILD": {"Male": "Son", "Female": "Daughter"},
    },
}

# The farmer's land ownership summary (derived.land_rollup) is no Master Data
# list, but its codes follow LAND_OWNERSHIP_TYPE, with hybrid for mixed parcels.
RENAMED["LAND_OWNERSHIP_SUMMARY"] = {"OWNER": "owner", "TENANT": "tenant", "HYBRID": "hybrid"}

# Stored columns that hold these codes: column -> (list, the registers whose
# rows have it). The migration rewrites them in the register, history and
# intake tables of those registers; a *_types / *_sources column is a JSON
# array of codes.
STORED: dict[str, tuple[str, tuple[str, ...]]] = {
    "gender": ("GENDER", ("farmers", "household_members")),
    "marital_status": ("MARITAL_STATUS", ("farmers", "household_members")),
    "education_level": ("EDUCATION_LEVEL", ("farmers", "household_members")),
    "relationship_to_the_head": ("RELATIONSHIP_TO_HEAD", ("household_members",)),
    "source_of_income": ("SOURCE_OF_INCOME", ("farmers",)),
    "income_sources": ("SOURCE_OF_INCOME", ("farmers",)),
    "language_spoken": ("LANGUAGE", ("farmers",)),
    "local_language": ("LANGUAGE", ("farmers",)),
    "mother_tongue": ("LANGUAGE", ("farmers",)),
    "farming_type": ("FARMING_TYPE", ("farmers", "lands")),
    "land_ownership": ("LAND_OWNERSHIP_SUMMARY", ("farmers",)),
    "land_ownership_type": ("LAND_OWNERSHIP_TYPE", ("lands",)),
    "phone_type": ("PHONE_NUMBER_TYPE", ("farmer_phones",)),
    "farmer_cluster_role": ("FARMER_CLUSTER_ROLE", ("membership_details",)),
    "primary_commodity": ("CROP_COMMODITY", ("membership_details",)),
    "commodity": ("CROP_COMMODITY", ("crops",)),
    "livestock_type": ("LIVESTOCK_TYPE", ("livestocks",)),
    "disease_type": ("LIVESTOCK_DISEASE", ("livestocks",)),
    "water_source": ("WATER_SOURCE", ("farm_inputs",)),
    "water_sources": ("WATER_SOURCE", ("crops", "farm_inputs", "livestocks")),
    "livestock_water_source": ("WATER_SOURCE", ("farm_inputs",)),
    "livestock_water_sources": ("WATER_SOURCE", ("farm_inputs",)),
    "machinery_type": ("FARM_MACHINERY", ("farm_inputs",)),
    "machinery_types": ("FARM_MACHINERY", ("farm_inputs",)),
    "finance_access_type": ("FINANCE_ACCESS_TYPE", ("farm_inputs",)),
    "finance_access_types": ("FINANCE_ACCESS_TYPE", ("farm_inputs",)),
}


def current(list_id: str, value, gender=None):
    """The code a value has now: a replaced code becomes its new code, anything else is unchanged.

    A code the pack removed in favour of one per gender (BY_GENDER) becomes the
    new code for that gender (Male / Female in any letter case, or M / F).
    """
    if not isinstance(value, str):
        return value
    split = BY_GENDER.get(list_id, {}).get(value)
    if split:
        sex = {"MALE": "Male", "M": "Male", "FEMALE": "Female", "F": "Female"}.get(str(gender or "").strip().upper())
        return split.get(sex, value)
    return RENAMED.get(list_id, {}).get(value, value)
