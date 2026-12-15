import re


FARMER_ID_FORMAT = "Farmer ID must be FR- followed by exactly 10 digits"


def is_farmer_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"FR-[0-9]{10}", value) is not None
