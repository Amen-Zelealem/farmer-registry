"""The rule for a person's name, applied on the server for every source.

A name is 1 to 100 characters: letters (any script, Ge'ez included), combining
marks, spaces, apostrophes and hyphens, with at least one letter. The staff UI
applies the same rule from the name widgets' `widget-data-validation`
(register-metadata/g2p_register_sections.sql); this module covers what has no browser:
ODK submissions, partner messages and API change requests.

The Crop register refuses any other name, so Farmer must not accept one that
would break enrichment. Registers cannot import each other's code, so the rule
is kept here, character for character as Crop applies it.

The names in Amharic are written in Ethiopic (Ge'ez) script whatever the
farmer's language is, so they take only Ethiopic letters, one space between
words: the ODK form's constraint on the same questions (AMHARIC_PATTERN), and
the staff UI's pattern for them (register-metadata/g2p_register_sections.sql). G2R-625.

This module has no database or framework imports, so it can be tested alone.
"""

import re
import unicodedata

MAX_LENGTH = 100

# field -> the name as the form calls it
NAME_LABELS = {
    "first_name": "First name (English)",
    "middle_name": "Father's name (English)",
    "last_name": "Grandfather's name (English)",
    "first_name_local": "First name (farmer's language)",
    "middle_name_local": "Father's name (farmer's language)",
    "last_name_local": "Grandfather's name (farmer's language)",
    "first_name_amharic": "First name (Amharic)",
    "father_name_amharic": "Father's name (Amharic)",
    "grandfather_name_amharic": "Grandfather's name (Amharic)",
}

# The names in Amharic, and the ODK form's rule for them: Ethiopic syllables
# (U+1200-U+135A), single spaces. Each word starts with a syllable; the
# combining marks (U+135D-U+135F) may only follow one, never stand alone.
AMHARIC_FIELDS = frozenset({"first_name_amharic", "father_name_amharic", "grandfather_name_amharic"})
AMHARIC_PATTERN = re.compile(r"^[\u1200-\u135a][\u1200-\u135a\u135d-\u135f]*( [\u1200-\u135a][\u1200-\u135a\u135d-\u135f]*)*$")

MESSAGE = "{label}: use letters only (spaces, apostrophes and hyphens allowed)."
MESSAGE_AMHARIC = "{label}: use Amharic (Ethiopic script) letters only, with single spaces between words."
MESSAGE_TOO_LONG = "{label}: too long. Enter at most {max} characters."


def name_issue(value, amharic: bool = False) -> str | None:
    """"letters", "amharic" or "length" when the name breaks the rule, else None."""
    if not isinstance(value, str):
        return "letters"
    cleaned = unicodedata.normalize("NFC", value.strip())
    if len(cleaned) > MAX_LENGTH:
        return "length"
    if amharic:
        return None if AMHARIC_PATTERN.match(cleaned) else "amharic"
    if (
        not cleaned
        or not any(char.isalpha() for char in cleaned)
        or any(
            not unicodedata.category(char).startswith(("L", "M")) and char not in " '-\u2019"
            for char in cleaned
        )
    ):
        return "letters"
    return None


def name_problems(record: dict, labels: dict[str, str] = NAME_LABELS) -> list[str]:
    """One sentence per name in the record that breaks the rule.

    Only names that are present are checked; whether a name is required is the
    form's rule, not this one.
    """
    problems = []
    for field, label in labels.items():
        value = record.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        issue = name_issue(value, amharic=field in AMHARIC_FIELDS)
        if issue == "length":
            problems.append(MESSAGE_TOO_LONG.format(label=label, max=MAX_LENGTH))
        elif issue == "amharic":
            problems.append(MESSAGE_AMHARIC.format(label=label))
        elif issue:
            problems.append(MESSAGE.format(label=label))
    return problems
