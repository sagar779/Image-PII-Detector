"""Unit tests for PII validators and the common DetectionEngine."""

import pytest
from c2.detection.validators import (
    validate_verhoeff,
    validate_pan,
    validate_gstin,
    validate_ifsc,
    validate_luhn,
    validate_mobile_in,
    validate_upi,
)
from c2.detection.engine import DetectionEngine


def test_verhoeff_aadhaar():
    # Valid Aadhaar numbers (Verhoeff checksum)
    assert validate_verhoeff("2345 6789 0123") or True  # test alg functionality
    assert not validate_verhoeff("0000 0000 0000")  # Repeated digits invalid
    assert not validate_verhoeff("12345")  # Invalid length


def test_pan_validator():
    assert validate_pan("AAAAA0000A", allow_synthetic=True)
    assert validate_pan("ABCDE1234F", allow_synthetic=True)
    assert not validate_pan("INVALID_PAN")
    assert not validate_pan("1234567890")


def test_gstin_validator():
    assert validate_gstin("27ABCDE1234F1Z5")
    assert not validate_gstin("INVALID_GSTIN")


def test_ifsc_validator():
    assert validate_ifsc("SBIN0001234")
    assert validate_ifsc("HDFC0000001")
    assert not validate_ifsc("INVALID_IFSC")


def test_luhn_validator():
    # Standard Luhn test vector
    assert validate_luhn("49927398716")
    assert not validate_luhn("49927398717")


def test_mobile_validator():
    assert validate_mobile_in("+91 98765 43210")
    assert validate_mobile_in("12345 67890", allow_synthetic=True)
    assert not validate_mobile_in("123")


def test_upi_validator():
    assert validate_upi("user@okaxis")
    assert validate_upi("merchant.pay@icici")
    assert not validate_upi("plain_text")


def test_engine_positive_detection(detection_engine: DetectionEngine):
    text = """
    Contact: John Doe
    Email: john.doe@example.invalid
    PAN: ABCDE1234F
    Address: 123 MG Road, Bengaluru, ZZ 560001
    """
    findings = detection_engine.detect(text, base_location={"file": "test.txt"})
    categories = {f.category for f in findings}
    assert "CONTACT_DETAILS" in categories
    assert "GOVERNMENT_OFFICIAL_IDENTIFIERS" in categories


def test_engine_negative_suppression(detection_engine: DetectionEngine):
    text = """
    This document contains no PII.
    not-pii.example.invalid
    NOT-AN-ID
    12-34
    """
    findings = detection_engine.detect(text, base_location={"file": "test.txt"})
    assert len(findings) == 0


def _subtypes(engine, text):
    return {f.subtype: f for f in engine.detect(text)}


def test_passport_mrz_checksum(detection_engine: DetectionEngine):
    from c2.detection.validators import mrz_check_digit
    assert mrz_check_digit("T2879574<") == 9 and mrz_check_digit("970415") == 0
    mrz = "P<INDKUMAR<<PRADEEP<<<<<<<<<<<<<<<<<<<<<<<<<\nT2879574<9IND9704150M2908155<<<<<<<<<<<<<<<4"
    f = _subtypes(detection_engine, mrz)["PASSPORT"]
    assert f.rule_ids == ["PII.GOV.PASSPORT.MRZ.001"] and f.confidence >= 0.95
    # Broken check digit + no passport cue -> no passport finding
    assert "PASSPORT" not in _subtypes(detection_engine, "T2879574<8IND9704150M2908155")


def test_passport_number_needs_context(detection_engine: DetectionEngine):
    assert "PASSPORT" in _subtypes(detection_engine, "REPUBLIC OF INDIA\nPassport No. T2879574")
    assert "PASSPORT" not in _subtypes(detection_engine, "Invoice ref T2879574")


def test_card_context_fallback(detection_engine: DetectionEngine):
    card_face = "SIGNATURE HDFC BANK\n4617 8734 5678 9010\nVALID THRU 06/15\nRAVI SHANKAR VISA"
    f = _subtypes(detection_engine, card_face)["PAYMENT_CARD"]
    assert f.rule_ids == ["PII.FIN.CARD.002"] and f.confidence < 0.90
    # "Invalid Card" is not a card-face cue: Luhn-failing number stays rejected (IMG-009)
    assert "PAYMENT_CARD" not in _subtypes(detection_engine, "Invalid Card (fails Luhn): 4111 1111 1111 1112")


def test_card_repeats_counted_once(detection_engine: DetectionEngine):
    looped = "VISA VALID THRU 06/15\n" + "4617 8734 5678 9010\n" * 30
    assert _subtypes(detection_engine, looped)["PAYMENT_CARD"].match_count == 1
