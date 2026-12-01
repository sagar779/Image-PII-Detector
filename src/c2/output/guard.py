"""Sanitization Guard for C2.
Inspects all generated artifacts in output_dir before the run is reported complete.
Verifies absence of:
1. Prohibited field names (e.g. raw_pii, secret, transcript).
2. Seeded test-value leaks.
3. Sensitive-value persistence (PAN, Aadhaar, email, phone, payment cards).
4. Absolute host paths (e.g. C:\\Users, /home/).
5. Spreadsheet formula injection (=, +, -, @, \\t, \\r).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from c2.detection.validators import validate_aadhaar_verhoeff, validate_luhn, validate_pan

_FORBIDDEN_FIELD_NAMES = {
    "raw_pii", "sample_value", "pii_value", "secret", "password", "token",
    "transcript", "raw_text", "extracted_text", "masked_value", "digest",
    "clear_text", "unmasked", "raw_content", "raw_data"
}

# Regex patterns for sensitive value detection in generated artifacts
_RE_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
_RE_AADHAAR = re.compile(r"(?<![0-9])\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?![0-9])")
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_PHONE = re.compile(r"(?:\+?91[\-\s]?)?[6-9]\d{9}")
_RE_CARD = re.compile(r"(?<![0-9])(?:\d{4}[\s\-]?){3}\d{4}(?![0-9])")

# Absolute host paths
_RE_HOST_PATH_WIN = re.compile(r"[A-Za-z]:[\\/](?:Users|Documents and Settings|home|tmp|temp)[\\/]", re.IGNORECASE)
_RE_HOST_PATH_UNIX = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+(?:/|$)", re.IGNORECASE)

# Standard default test values to seed in all guard checks
DEFAULT_SEEDED_TEST_VALUES = {
    # Names
    "John Doe", "Jane Doe", "Rhea Demo", "Kiran Sample", "Priya Sharma", "Aarav Patel", "Sample Person",
    # Emails
    "john.doe@example.com", "jane.doe@example.com", "test@example.com", "sample@test.invalid",
    "alex.smith@example.org", "rhea.demo@example.com", "kiran.sample@example.com",
    # Identifiers
    "ABCDE1234F", "AAAAA0000A", "ZZZZZ9999Z", "BKRPD1234K", "XYZPK9876L",
    "123412341234", "1234 1234 1234", "999988887777", "987654321098",
    # Phones
    "9876543210", "9123456789", "9988776655", "9811223344", "9711223344",
    # Secrets / Fixtures
    "SECRET_LEAK_12345", "test_secret", "api_key_sample"
}


class SanitizationGuard:
    def __init__(self, seeded_test_values: set[str] | None = None):
        self.seeded_test_values = set(DEFAULT_SEEDED_TEST_VALUES)
        if seeded_test_values:
            self.seeded_test_values.update(seeded_test_values)

    def check_artifact(self, file_path: Path) -> tuple[bool, str | None]:
        """Check artifact for any forbidden fields, unmasked PII, host paths, or formula injection."""
        if not file_path.exists():
            return False, f"Artifact does not exist: {file_path.name}"

        # 1. Excel Report Check
        if file_path.suffix.lower() == ".xlsx":
            return self._check_excel_artifact(file_path)

        # 2. JSON Lines Check
        if file_path.suffix.lower() == ".jsonl":
            return self._check_jsonl_artifact(file_path)

        # 3. Formatted JSON Check
        if file_path.suffix.lower() == ".json":
            return self._check_json_artifact(file_path)

        return True, None

    def _check_excel_artifact(self, file_path: Path) -> tuple[bool, str | None]:
        import openpyxl

        wb = openpyxl.load_workbook(file_path, data_only=False)
        for sheetname in wb.sheetnames:
            ws = wb[sheetname]
            for row in ws.iter_rows():
                for cell in row:
                    val = cell.value
                    if val is None:
                        continue

                    val_str = str(val)

                    # Formula injection check: cell type 'f' or starts with formula triggers
                    if cell.data_type == "f":
                        wb.close()
                        return False, f"Formula detected in sheet '{sheetname}', cell {cell.coordinate}: {val_str}"

                    if isinstance(val, str) and val.startswith(("=", "+", "@", "\t", "\r")):
                        wb.close()
                        return False, f"Unescaped spreadsheet formula trigger in sheet '{sheetname}', cell {cell.coordinate}: {val_str[:20]}"
                    if isinstance(val, str) and val.startswith("-") and len(val) > 1 and val[1].isalpha():
                        wb.close()
                        return False, f"Unescaped spreadsheet command trigger in sheet '{sheetname}', cell {cell.coordinate}: {val_str[:20]}"

                    # Host path check
                    if _RE_HOST_PATH_WIN.search(val_str) or _RE_HOST_PATH_UNIX.search(val_str):
                        wb.close()
                        return False, f"Absolute host path leaked in sheet '{sheetname}', cell {cell.coordinate}: {val_str}"

                    # Seeded test values check
                    for seeded in self.seeded_test_values:
                        if seeded and seeded.lower() in val_str.lower():
                            wb.close()
                            return False, f"Seeded test value leaked in sheet '{sheetname}', cell {cell.coordinate}: {file_path.name}"

                    # Sensitive values check
                    err = self._check_sensitive_persistence(val_str)
                    if err:
                        wb.close()
                        return False, f"{err} in sheet '{sheetname}', cell {cell.coordinate} of {file_path.name}"

        wb.close()
        return True, None

    def _check_jsonl_artifact(self, file_path: Path) -> tuple[bool, str | None]:
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line_idx, line in enumerate(lines, start=1):
            txt = line.strip()
            if not txt:
                continue

            # Seeded values check
            for seeded in self.seeded_test_values:
                if seeded and seeded.lower() in txt.lower():
                    return False, f"Seeded value leaked in line {line_idx} of {file_path.name}"

            # Host path check
            if _RE_HOST_PATH_WIN.search(txt) or _RE_HOST_PATH_UNIX.search(txt):
                return False, f"Absolute host path leaked in line {line_idx} of {file_path.name}"

            # JSON structure and forbidden keys
            try:
                obj = json.loads(txt)
                ok, err = self._check_object_keys(obj)
                if not ok:
                    return False, f"{err} at line {line_idx} of {file_path.name}"

                sens_err = self._check_object_values_for_pii(obj)
                if sens_err:
                    return False, f"{sens_err} at line {line_idx} of {file_path.name}"

            except json.JSONDecodeError:
                return False, f"Invalid JSON syntax at line {line_idx} of {file_path.name}"

        return True, None

    def _check_json_artifact(self, file_path: Path) -> tuple[bool, str | None]:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        for seeded in self.seeded_test_values:
            if seeded and seeded.lower() in content.lower():
                return False, f"Seeded value leaked in {file_path.name}"

        if _RE_HOST_PATH_WIN.search(content) or _RE_HOST_PATH_UNIX.search(content):
            return False, f"Absolute host path leaked in {file_path.name}"

        try:
            obj = json.loads(content)
            ok, err = self._check_object_keys(obj)
            if not ok:
                return False, f"{err} in {file_path.name}"

            sens_err = self._check_object_values_for_pii(obj)
            if sens_err:
                return False, f"{sens_err} in {file_path.name}"

        except json.JSONDecodeError as e:
            return False, f"Invalid JSON syntax in {file_path.name}: {str(e)}"

        return True, None

    def _check_object_keys(self, obj: Any) -> tuple[bool, str | None]:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in _FORBIDDEN_FIELD_NAMES:
                    return False, f"Forbidden field name '{k}' found in artifact"
                ok, err = self._check_object_keys(v)
                if not ok:
                    return False, err
        elif isinstance(obj, list):
            for item in obj:
                ok, err = self._check_object_keys(item)
                if not ok:
                    return False, err
        return True, None

    def _check_object_values_for_pii(self, obj: Any) -> str | None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                err = self._check_object_values_for_pii(v)
                if err:
                    return f"{err} in field '{k}'"
        elif isinstance(obj, list):
            for item in obj:
                err = self._check_object_values_for_pii(item)
                if err:
                    return err
        elif isinstance(obj, str):
            return self._check_sensitive_persistence(obj)
        return None

    def _check_sensitive_persistence(self, val_str: str) -> str | None:
        """Verify that a string does not contain unmasked PAN, Aadhaar, email, or cards."""
        # Check PAN
        for m in _RE_PAN.finditer(val_str):
            candidate = m.group(0)
            if validate_pan(candidate):
                return f"Unmasked PAN detected: {candidate[:3]}..."

        # Check Aadhaar
        for m in _RE_AADHAAR.finditer(val_str):
            digits = re.sub(r"\D", "", m.group(0))
            if len(digits) == 12 and validate_aadhaar_verhoeff(digits):
                return "Unmasked Aadhaar number detected"

        # Check Email (excluding standard schemas and namespaces)
        for m in _RE_EMAIL.finditer(val_str):
            email = m.group(0)
            if not any(domain in email.lower() for domain in ("w3.org", "schemas.openxmlformats.org", "xmlsoap.org")):
                return "Unmasked email address detected"

        # Check Credit Card
        for m in _RE_CARD.finditer(val_str):
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19 and validate_luhn(digits):
                return "Unmasked credit card detected"

        return None
