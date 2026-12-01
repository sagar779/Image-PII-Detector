"""Validators for Indian and Global PII Identifiers."""

import re

# --- Verhoeff Algorithm for Aadhaar ---
_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]

_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def validate_verhoeff(number: str) -> bool:
    """Validate a numeric string using Verhoeff algorithm."""
    clean = re.sub(r"[\s\-]", "", number)
    if not clean.isdigit() or len(clean) != 12:
        return False
    # Check for repeated digits like 000000000000 or 111111111111
    if len(set(clean)) == 1:
        return False
    c = 0
    reversed_digits = [int(x) for x in reversed(clean)]
    for i, digit in enumerate(reversed_digits):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][digit]]
    return c == 0


validate_aadhaar_verhoeff = validate_verhoeff


def validate_pan(pan: str, allow_synthetic: bool = True) -> bool:
    """Validate Indian Permanent Account Number (PAN)."""
    clean = pan.strip().upper()
    if not re.match(r"^[A-Z]{5}[0-9]{4}[A-Z]$", clean):
        return False
    if allow_synthetic:
        return True
    # Production check: 4th char must be entity type
    return clean[3] in "CPHFATBLJG"


def validate_gstin(gstin: str) -> bool:
    """Validate Indian Goods and Services Tax Identification Number (GSTIN)."""
    clean = gstin.strip().upper()
    if not re.match(r"^\d{2}[A-Z]{5}\d{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$", clean):
        return False
    # Embedded PAN check
    return validate_pan(clean[2:12], allow_synthetic=True)


def validate_ifsc(ifsc: str) -> bool:
    """Validate Indian Financial System Code (IFSC)."""
    clean = ifsc.strip().upper()
    return bool(re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", clean))


def validate_luhn(card_number: str) -> bool:
    """Validate payment card number using Luhn algorithm."""
    clean = re.sub(r"[\s\-]", "", card_number)
    if not clean.isdigit() or not (10 <= len(clean) <= 19):
        return False
    digits = [int(c) for c in clean]
    checksum = 0
    reverse_digits = digits[::-1]
    for i, digit in enumerate(reverse_digits):
        if i % 2 == 1:
            doubled = digit * 2
            checksum += doubled - 9 if doubled > 9 else doubled
        else:
            checksum += digit
    return checksum % 10 == 0


def mrz_check_digit(field: str) -> int:
    """ICAO 9303 check digit: weights 7,3,1; digits as-is, A-Z = 10-35, '<' = 0."""
    total = 0
    for i, ch in enumerate(field):
        v = int(ch) if ch.isdigit() else (ord(ch) - 55 if ch.isalpha() else 0)
        total += v * (7, 3, 1)[i % 3]
    return total % 10


def validate_mrz_line2(doc_no: str, doc_cd: str, dob: str, dob_cd: str, exp: str, exp_cd: str) -> bool:
    """Passport MRZ line 2: document number, birth date and expiry date check digits all match."""
    return all(mrz_check_digit(f) == int(cd) for f, cd in ((doc_no, doc_cd), (dob, dob_cd), (exp, exp_cd)))


def validate_mobile_in(mobile: str, allow_synthetic: bool = True) -> bool:
    """Validate Indian mobile phone number."""
    clean = re.sub(r"[\s\-\+\(\)]", "", mobile)
    if clean.startswith("91") and len(clean) == 12:
        clean = clean[2:]
    if clean.startswith("0") and len(clean) == 11:
        clean = clean[1:]
    if len(clean) != 10 or not clean.isdigit():
        return False
    if allow_synthetic:
        return True
    return clean[0] in "6789"


def validate_upi(upi_id: str) -> bool:
    """Validate Virtual Payment Address / UPI ID."""
    clean = upi_id.strip()
    return bool(re.match(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}$", clean))
