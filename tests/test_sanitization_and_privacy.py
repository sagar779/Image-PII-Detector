"""Tests for Sanitization and Zero Raw PII invariants."""

from pathlib import Path
from c2.evidence.sanitizer import sanitize_location
from c2.output.guard import SanitizationGuard


def test_location_sanitizer():
    # Person name replacement
    raw_path = "/HR/Employees/Sample_Person/PAN_AAAAA0000A.pdf"
    clean_path = sanitize_location(raw_path)
    assert "Sample_Person" not in clean_path
    assert "AAAAA0000A" not in clean_path
    assert "{PERSON}" in clean_path
    assert "{IDENTIFIER}" in clean_path


def test_sanitization_guard_catches_leaks(tmp_path: Path):
    guard = SanitizationGuard(seeded_test_values={"SECRET_LEAK_12345"})

    bad_file = tmp_path / "findings.jsonl"
    with open(bad_file, "w", encoding="utf-8") as f:
        f.write('{"finding_id": "PDM-001", "raw_pii": "SECRET_LEAK_12345"}\n')

    passed, err = guard.check_artifact(bad_file)
    assert not passed
    assert "leaked" in err.lower() or "forbidden" in err.lower()
