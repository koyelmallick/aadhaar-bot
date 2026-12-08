"""Column layout, value cleaning and masking.

Pure functions only - no network, no Telegram, no Google. Easy to test.
"""

from __future__ import annotations

import re

# The sheet columns this bot writes to, in the order the data is collected.
# key -> (canonical sheet header, accepted aliases)
FIELDS: dict[str, tuple[str, list[str]]] = {
    "team_tag": ("Team Tag", ["team tag", "team"]),
    "name": ("Candidate Name", ["candidate name", "name", "candidates name"]),
    "father_name": ("Father Name", ["father name", "fathers name", "father s name"]),
    "surname": ("Surname", ["surname", "last name", "family name"]),
    "gender": ("Gender", ["gender", "sex"]),
    "dob": ("DOB", ["dob", "date of birth", "d o b"]),
    "address": ("Permanent address", ["permanent address", "address", "permanent addr"]),
    "pincode": ("Pincode", ["pincode", "pin code", "pin"]),
    "city": ("City Name", ["city name", "city"]),
    "state": ("State Name", ["state name", "state"]),
    "aadhaar_number": ("Aadhar No", ["aadhar no", "aadhaar no", "aadhar number", "aadhaar number", "aadhar"]),
}

# Written into every new row, because every data row in the hiring sheet begins
# with this value in the first column.
DEFAULT_TEAM_TAG = "Others"

# Friendly labels used in the Telegram preview.
LABELS: dict[str, str] = {
    "name": "Name",
    "father_name": "Father's name",
    "surname": "Surname",
    "gender": "Gender",
    "dob": "Date of birth",
    "aadhaar_number": "Aadhaar number",
    "address": "Address",
    "pincode": "Pincode",
    "city": "City",
    "state": "State",
}

# Order the preview is shown in (address last, it is long).
PREVIEW_ORDER = [
    "name",
    "father_name",
    "surname",
    "dob",
    "gender",
    "aadhaar_number",
    "pincode",
    "city",
    "state",
    "address",
]

# Order the "Fix" keyboard is shown in.
FIX_ORDER = [
    "name",
    "father_name",
    "surname",
    "dob",
    "gender",
    "aadhaar_number",
    "address",
    "pincode",
    "city",
    "state",
]


def normalize_header(text: str) -> str:
    """Make a header comparable: lowercase, single spaces, no punctuation."""
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def header_lookup(headers: list[str]) -> dict[str, int]:
    """Map our field keys to a 1-based column index, using aliases.

    Raises KeyError with a readable message if a required column is missing.
    """
    normalised = [normalize_header(h) for h in headers]
    found: dict[str, int] = {}
    missing: list[str] = []

    for key, (canonical, aliases) in FIELDS.items():
        candidates = {normalize_header(canonical)} | {normalize_header(a) for a in aliases}
        hit = next(
            (i + 1 for i, h in enumerate(normalised) if h in candidates),
            None,
        )
        if hit is None:
            missing.append(canonical)
        else:
            found[key] = hit

    if missing:
        raise KeyError(
            "These columns were not found in row 1 of your sheet: "
            + ", ".join(missing)
        )
    return found


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def normalize_aadhaar(value: str) -> str:
    """Return the plain 12 digits, with no spaces.

    Aadhaar's Verhoeff checksum is not enforced: a card that reads as 12 digits
    but fails the checksum is more likely an OCR slip than a fake card, and the
    human confirm step is what catches bad reads.
    """
    d = digits(value)
    if len(d) != 12:
        return ""
    return d


def normalize_dob(value: str) -> str:
    """Normalise to DD/MM/YYYY. Keeps a bare 4-digit year as-is."""
    raw = (value or "").strip()
    if not raw:
        return ""

    if re.fullmatch(r"(19|20)\d{2}", raw):
        return raw

    # YYYY-MM-DD / YYYY/MM/DD
    m = re.fullmatch(r"((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m:
        y, mo, d = m.groups()
        return f"{int(d):02d}/{int(mo):02d}/{y}"

    # DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.]((?:19|20)\d{2})", raw)
    if m:
        d, mo, y = m.groups()
        return f"{int(d):02d}/{int(mo):02d}/{y}"

    return raw


def normalize_gender(value: str) -> str:
    v = (value or "").strip().lower()
    if v.startswith("m"):
        return "Male"
    if v.startswith("f"):
        return "Female"
    if v.startswith("t"):
        return "Transgender"
    return ""


def normalize_pincode(value: str) -> str:
    d = digits(value)
    return d[:6] if len(d) >= 6 else ""


def normalize_text(value: str) -> str:
    """Collapse whitespace/newlines into a single clean line."""
    return re.sub(r"\s+", " ", (value or "")).strip()


def titlecase_if_shouting(value: str) -> str:
    """Aadhaar prints names in caps; make them readable without touching real case."""
    if value and value == value.upper() and any(c.isalpha() for c in value):
        return value.title()
    return value


FIELD_NORMALISERS = {
    "team_tag": lambda v: titlecase_if_shouting(normalize_text(v)),
    "name": lambda v: titlecase_if_shouting(normalize_text(v)),
    "father_name": lambda v: titlecase_if_shouting(normalize_text(v)),
    "surname": lambda v: titlecase_if_shouting(normalize_text(v)),
    "gender": normalize_gender,
    "dob": normalize_dob,
    "address": normalize_text,
    "pincode": normalize_pincode,
    "city": lambda v: titlecase_if_shouting(normalize_text(v)),
    "state": lambda v: titlecase_if_shouting(normalize_text(v)),
    "aadhaar_number": normalize_aadhaar,
}


def _move_to_end(tokens: list[str], family: str) -> str:
    """Put the family name last, keeping everything else in order."""
    rest = [t for t in tokens if t.lower() != family.lower()]
    if not rest:
        return " ".join(tokens)
    return " ".join(rest + [family])


def split_name(full_name: str, father_name: str) -> tuple[str, str, str]:
    """Return (candidate, father, surname) with the surname moved to the end.

    Aadhaar cards print names in whatever order the person enrolled with, so
    "Kotar Gemabhai" and "Gemabhai Kotar" both appear in the wild. The father's
    name is the reliable clue: whatever word the candidate and the father share
    is the family name.

        "Gopalkumar Gemabhai Kotar" + "Kotar Gemabhai"
        -> ("Gopalkumar Gemabhai Kotar", "Gemabhai Kotar", "Kotar")

        "KUMAR RAMESH" + "KUMAR SURESH"
        -> ("Ramesh Kumar", "Suresh Kumar", "Kumar")

    If the two names share nothing, the names are left exactly as printed and
    the surname comes back empty rather than guessed.
    """
    full = titlecase_if_shouting(normalize_text(full_name))
    father = titlecase_if_shouting(normalize_text(father_name))
    tokens = full.split()
    father_tokens = father.split()

    if len(tokens) < 2 or len(father_tokens) < 1:
        return full, father, ""

    father_lower = {t.lower() for t in father_tokens}
    # Single letters are initials, not family names.
    shared = [t for t in tokens if len(t) > 1 and t.lower() in father_lower]
    if not shared:
        return full, father, ""

    # The shared word that sits furthest right in the candidate's name is the
    # family name; anything before it is a given or middle name.
    family = shared[-1]

    candidate = _move_to_end(tokens, family)
    father_fixed = _move_to_end(father_tokens, family) if family.lower() in father_lower else father
    return candidate, father_fixed, family


def clean(values: dict[str, str]) -> dict[str, str]:
    """Run every known field through its normaliser."""
    out = {
        key: FIELD_NORMALISERS[key]((values or {}).get(key, "") or "")
        for key in FIELDS
    }
    out["name"], out["father_name"], out["surname"] = split_name(
        out["name"], out["father_name"]
    )
    out["team_tag"] = out["team_tag"] or DEFAULT_TEAM_TAG
    return out


def build_row(values: dict[str, str], column_map: dict[str, int], width: int) -> list[str]:
    """Build one sheet row of `width` cells from extracted values."""
    row = [""] * width
    for key, col in column_map.items():
        if col <= width:
            row[col - 1] = values.get(key, "") or ""
    return row


def mask_aadhaar(value: str) -> str:
    """XXXX XXXX 9012 - used in logs, never in the sheet."""
    d = digits(value)
    return f"XXXX XXXX {d[-4:]}" if len(d) >= 4 else "XXXX XXXX XXXX"


def aadhaar_key(value: str) -> str:
    """Stable key for duplicate detection."""
    return digits(value)
