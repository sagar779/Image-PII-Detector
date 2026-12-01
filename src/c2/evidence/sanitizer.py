"""Token-mode path and location sanitizer for C2.
Replaces sensitive tokens in resource paths, locators, and metadata with canonical placeholders:
{PERSON}, {IDENTIFIER}, {CONTACT}, {ACCOUNT}, {DATE}, {TARGET_ROOT}.
Forbidden: partial masking, hashing or retaining raw values or absolute host paths.
"""

from __future__ import annotations

import re
from typing import Any

# Regular expressions for sensitive tokens in file paths and object keys
_RE_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
_RE_AADHAAR = re.compile(r"(?<![0-9])\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?![0-9])")
_RE_PASSPORT = re.compile(r"(?<![A-Za-z0-9])[A-PR-WYa-pr-wy][1-9]\d\s?\d{4}[1-9](?![A-Za-z0-9])")
_RE_VOTER = re.compile(r"(?<![A-Za-z0-9])[A-Z]{3}[0-9]{7}(?![A-Za-z0-9])")
_RE_CARD = re.compile(r"(?<![0-9])(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|6(?:011|5[0-9][0-9])[0-9]{12}|3[47][0-9]{13})(?![0-9])")
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_PHONE = re.compile(r"(?:\+?91[\-\s]?)?[6-9]\d{9}|\b\d{5}[\s\-]\d{5}\b")
_RE_DATE = re.compile(r"\b\d{4}[-_/]\d{2}[-_/]\d{2}\b|\b\d{2}[-_/]\d{2}[-_/]\d{4}\b")
_RE_PERSON_SAMPLE = re.compile(
    r"\b(?:Sample_Person|John_Doe|Jane_Doe|Rhea_Demo|Kiran_Sample|Priya_Sharma|Aarav_Patel)\b|"
    r"(?<=/)(?:Sample_Person|John_Doe|Jane_Doe|Rhea_Demo|Kiran_Sample|Priya_Sharma|Aarav_Patel)(?=/|\.|$)|"
    r"(?<=\\)(?:Sample_Person|John_Doe|Jane_Doe|Rhea_Demo|Kiran_Sample|Priya_Sharma|Aarav_Patel)(?=\\|\.|$)",
    re.IGNORECASE,
)

# Absolute host paths (Windows and Unix user home / root directories)
_RE_WIN_HOST_PATH = re.compile(r"^[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/][^\\/]+[\\/](?:Downloads|Desktop|Documents|AppData)?[\\/]?", re.IGNORECASE)
_RE_WIN_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:[\\/]")
_RE_UNIX_HOST_PATH = re.compile(r"^/(?:home|Users)/[^/\s]+[\\/]?", re.IGNORECASE)


def sanitize_location(path_or_locator: str) -> str:
    """Sanitize any file path, sheet name, column name, or locator string."""
    if not path_or_locator:
        return ""

    sanitized = str(path_or_locator)

    # 1. Normalize absolute host paths: do not persist user machine paths
    if _RE_WIN_HOST_PATH.search(sanitized):
        sanitized = _RE_WIN_HOST_PATH.sub("{TARGET_ROOT}/", sanitized)
    elif _RE_UNIX_HOST_PATH.search(sanitized):
        sanitized = _RE_UNIX_HOST_PATH.sub("{TARGET_ROOT}/", sanitized)
    elif _RE_WIN_DRIVE_PREFIX.search(sanitized):
        sanitized = _RE_WIN_DRIVE_PREFIX.sub("{TARGET_ROOT}/", sanitized)

    # Normalize backslashes to forward slashes for cross-platform locators
    sanitized = sanitized.replace("\\", "/")

    # 2. Replace email / contact
    sanitized = _RE_EMAIL.sub("{CONTACT}", sanitized)
    sanitized = _RE_PHONE.sub("{CONTACT}", sanitized)

    # 3. Replace official identifiers and financial accounts
    sanitized = _RE_PAN.sub("{IDENTIFIER}", sanitized)
    sanitized = _RE_AADHAAR.sub("{IDENTIFIER}", sanitized)
    sanitized = _RE_PASSPORT.sub("{IDENTIFIER}", sanitized)
    sanitized = _RE_VOTER.sub("{IDENTIFIER}", sanitized)
    sanitized = _RE_CARD.sub("{ACCOUNT}", sanitized)

    # 4. Replace person name segments in paths
    sanitized = _RE_PERSON_SAMPLE.sub("{PERSON}", sanitized)

    # 5. Replace dates
    sanitized = _RE_DATE.sub("{DATE}", sanitized)

    return sanitized


def sanitize_structure(data: Any) -> Any:
    """Recursively sanitize all string values in dictionaries and lists."""
    if isinstance(data, dict):
        return {k: sanitize_structure(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [sanitize_structure(item) for item in data]
    elif isinstance(data, str):
        return sanitize_location(data)
    else:
        return data
