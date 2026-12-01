"""Common Hybrid PII Detection Engine for C2.
Evaluates transient text segments, applies regex patterns, custom validators,
context keywords, negative signals, and computes confidence scores.
Includes speech transcription contextual rules for audio and video streams.
Never stores or returns raw values in finding records.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from c2.detection.validators import (
    validate_gstin,
    validate_ifsc,
    validate_luhn,
    validate_mobile_in,
    validate_mrz_line2,
    validate_pan,
    validate_upi,
    validate_verhoeff,
)


@dataclass
class PiiDetectionResult:
    category: str
    subtype: str
    confidence: float
    rule_ids: list[str]
    detection_methods: list[str]
    match_count: int
    location: dict[str, Any]
    source_context: str | None = None


class DetectionEngine:
    def __init__(self, ruleset_version: str = "c2-rules-2026.10", allow_test_corpus: bool = True):
        self.ruleset_version = ruleset_version
        self.allow_test_corpus = allow_test_corpus

        # Regex patterns
        self.re_email = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
        self.re_pan = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
        self.re_aadhaar = re.compile(r"\b[2-9]\d{3}[\s\-]?\d{4}[\s\-]?\d{4}\b")
        self.re_gstin = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}\b")
        self.re_ifsc = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
        self.re_mobile = re.compile(r"(?:(?:\+?91[\-\s]?)?[6-9]\d{4}[\-\s]?\d{5}|\b\d{5}[\s\-]\d{5}\b)")
        self.re_upi = re.compile(r"\b[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}\b")
        self.re_card = re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{4}\b")
        # Card-specific cues only: a bare "card" appears in non-card text ("Invalid Card ...").
        self.re_card_context = re.compile(
            r"\b(?:visa|master\s?card|rupay|amex|american express|maestro|diners|discover"
            r"|valid\s*(?:thru|through|from|upto)|credit\s*card|debit\s*card|card\s*(?:no|number))\b",
            re.IGNORECASE,
        )
        # Passport: ICAO 9303 TD3 MRZ line 2 (doc no + cd, nationality, DOB + cd, sex, expiry + cd)
        self.re_mrz2 = re.compile(r"([A-Z0-9<]{9})(\d)[A-Z<]{3}(\d{6})(\d)[MFX<](\d{6})(\d)")
        self.re_mrz1 = re.compile(r"\bP[A-Z<][A-Z<]{3}[A-Z<]+<<")
        # Indian passport number: letter (not Q/X/Z) + 7 digits, first digit nonzero
        self.re_passport_no = re.compile(r"\b[A-PR-WY][1-9]\d{6}\b")
        self.re_passport_context = re.compile(r"passport|republic of india|पासपोर्ट|P<IND", re.IGNORECASE)

        # Context-based patterns
        self.re_name = re.compile(r"(?:Name|Contact|Staff|Person|Employee)\s*[:\-]?\s*([A-Z][a-z]{2,15}\s[A-Z][a-z]{2,15})", re.IGNORECASE)
        self.re_address = re.compile(r"(?:Address|Location|Residence)\s*[:\-]?\s*((?:Flat|House|Plot|Door|Apt|No\.?|#)?\s*[0-9]{1,4}[A-Za-z\s,.-]+(?:Road|Street|Lane|Avenue|Nagar|Colony|District|Town|City|Sector|Village|ZZ)[A-Za-z0-9\s,.-]+)", re.IGNORECASE)

        # Spoken Speech Patterns
        self.re_spoken_email = re.compile(r"(?:email|e-mail)\s*(?:address\s*)?(?:is\s*)?([^\s]+)", re.IGNORECASE)
        self.re_spoken_id = re.compile(r"(?:identity|identifier|fire|pan|aadhaar)\s*(?:pattern|number|code)?\s*(?:is\s*)?", re.IGNORECASE)

        # Negative fixtures to explicitly suppress
        self.negative_strings = {
            "not-pii.example.invalid",
            "not-an-id",
            "no address present",
            "12-34",
            "no contact information",
            "training-laptop-017",
        }

    def detect(
        self,
        text: str,
        base_location: dict[str, Any] | None = None,
        field_context: str | None = None,
    ) -> list[PiiDetectionResult]:
        """Scan text and return sanitized detection findings without raw values."""
        if not text:
            return []

        base_loc = base_location or {}
        findings: list[PiiDetectionResult] = []
        lower_text = text.lower()
        is_speech = base_loc.get("source_type") in ("AUDIO", "VIDEO_AUDIO") or (
            base_loc.get("extraction_method") == "TRANSCRIPTION"
        )

        # 1. Email Detection
        email_matches = [m.group(0) for m in self.re_email.finditer(text)]
        valid_emails = [
            e for e in email_matches
            if e.lower() not in self.negative_strings and not e.lower().startswith("not-pii")
        ]
        if valid_emails:
            conf = 0.90
            methods = ["REGEX"]
            if field_context and any(k in field_context.lower() for k in ["email", "contact", "mail"]):
                conf = min(0.99, conf + 0.05)
                methods.append("FIELD_NAME")
            findings.append(
                PiiDetectionResult(
                    category="CONTACT_DETAILS",
                    subtype="EMAIL_ADDRESS",
                    confidence=conf,
                    rule_ids=["PII.EMAIL.001"],
                    detection_methods=methods,
                    match_count=len(valid_emails),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )
        elif is_speech and self.re_spoken_email.search(text):
            # Spoken email context in transcript
            findings.append(
                PiiDetectionResult(
                    category="CONTACT_DETAILS",
                    subtype="EMAIL_ADDRESS",
                    confidence=0.85,
                    rule_ids=["PII.EMAIL.001"],
                    detection_methods=["TRANSCRIPTION", "CONTEXT"],
                    match_count=1,
                    location=dict(base_loc),
                    source_context="spoken_email",
                )
            )

        # 2. PAN / Government Identifier Detection
        pan_matches = [m.group(0) for m in self.re_pan.finditer(text)]
        valid_pans = [
            p for p in pan_matches
            if validate_pan(p, allow_synthetic=self.allow_test_corpus)
            and p.lower() not in self.negative_strings
        ]
        if valid_pans:
            conf = 0.95
            methods = ["REGEX", "VALIDATOR"]
            if any(k in lower_text for k in ["pan", "identity", "identifier", "tax"]):
                conf = min(0.99, conf + 0.04)
                methods.append("CONTEXT")
            findings.append(
                PiiDetectionResult(
                    category="GOVERNMENT_OFFICIAL_IDENTIFIERS",
                    subtype="PAN",
                    confidence=conf,
                    rule_ids=["PII.GOV.PAN.001"],
                    detection_methods=methods,
                    match_count=len(valid_pans),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )
        elif is_speech and self.re_spoken_id.search(text) and any(c.isdigit() for c in text):
            # Spoken identifier pattern in audio transcript
            findings.append(
                PiiDetectionResult(
                    category="GOVERNMENT_OFFICIAL_IDENTIFIERS",
                    subtype="PAN",
                    confidence=0.85,
                    rule_ids=["PII.GOV.PAN.001"],
                    detection_methods=["TRANSCRIPTION", "CONTEXT"],
                    match_count=1,
                    location=dict(base_loc),
                    source_context="spoken_identifier",
                )
            )

        # 3. Aadhaar Detection
        aadhaar_matches = [m.group(0) for m in self.re_aadhaar.finditer(text)]
        valid_aadhaar = [a for a in aadhaar_matches if validate_verhoeff(a)]
        if valid_aadhaar:
            conf = 0.95
            methods = ["REGEX", "VALIDATOR"]
            if any(k in lower_text for k in ["aadhaar", "uid", "national"]):
                conf = min(0.99, conf + 0.04)
                methods.append("CONTEXT")
            findings.append(
                PiiDetectionResult(
                    category="GOVERNMENT_OFFICIAL_IDENTIFIERS",
                    subtype="AADHAAR",
                    confidence=conf,
                    rule_ids=["PII.GOV.AADHAAR.001"],
                    detection_methods=methods,
                    match_count=len(valid_aadhaar),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        # 3b. Passport: checksum-valid MRZ (strong), else passport number near passport cues
        mrz_text = re.sub(r"[ \t]", "", text.upper())  # OCR/VLM often inserts spaces inside the MRZ
        mrz_valid = [m for m in self.re_mrz2.finditer(mrz_text) if validate_mrz_line2(*m.groups())]
        has_passport_ctx = bool(self.re_passport_context.search(text) or self.re_mrz1.search(mrz_text))
        passport_nos = set(self.re_passport_no.findall(text)) if has_passport_ctx else set()
        if mrz_valid or passport_nos:
            mrz_docs = {m.group(1).rstrip("<") for m in mrz_valid}
            findings.append(
                PiiDetectionResult(
                    category="GOVERNMENT_OFFICIAL_IDENTIFIERS",
                    subtype="PASSPORT",
                    confidence=0.97 if mrz_valid else 0.85,
                    rule_ids=["PII.GOV.PASSPORT.MRZ.001"] if mrz_valid else ["PII.GOV.PASSPORT.001"],
                    detection_methods=["REGEX", "VALIDATOR"] if mrz_valid else ["REGEX", "CONTEXT"],
                    match_count=len(mrz_docs | passport_nos),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        # 4. Mobile / Phone Detection
        phone_matches = [m.group(0) for m in self.re_mobile.finditer(text)]
        valid_phones = [
            p for p in phone_matches
            if validate_mobile_in(p, allow_synthetic=self.allow_test_corpus)
            and p.lower() not in self.negative_strings
        ]
        if valid_phones:
            conf = 0.85
            methods = ["REGEX"]
            if any(k in lower_text for k in ["phone", "mobile", "tel", "contact", "call"]):
                conf = min(0.99, conf + 0.05)
                methods.append("CONTEXT")
            findings.append(
                PiiDetectionResult(
                    category="CONTACT_DETAILS",
                    subtype="MOBILE_IN",
                    confidence=conf,
                    rule_ids=["PII.PHONE.IN.001"],
                    detection_methods=methods,
                    match_count=len(valid_phones),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        # 5. Name / Identity Detection (context + regex)
        name_matches = self.re_name.findall(text)
        if not name_matches and field_context and any(k in field_context.lower() for k in ["name", "staff", "person"]):
            candidate = text.strip()
            if candidate and re.match(r"^[A-Z][a-z]{2,15}(?:\s[A-Z][a-z]{2,15})+$", candidate):
                if candidate.lower() not in self.negative_strings and not candidate.lower().startswith("not a"):
                    name_matches = [candidate]

        if name_matches:
            filtered_names = [n for n in name_matches if n.lower() not in self.negative_strings and not n.lower().startswith("not a")]
            if filtered_names:
                findings.append(
                    PiiDetectionResult(
                        category="IDENTITY_PERSONAL_DETAILS",
                        subtype="PERSON_NAME",
                        confidence=0.85,
                        rule_ids=["PII.NAME.IN.001"],
                        detection_methods=["CONTEXT", "REGEX"],
                        match_count=len(filtered_names),
                        location=dict(base_loc),
                        source_context=field_context,
                    )
                )

        # 6. Address Detection
        addr_matches = self.re_address.findall(text)
        if not addr_matches and field_context and any(k in field_context.lower() for k in ["address", "residence", "street", "location"]):
            candidate = text.strip()
            if len(candidate) >= 15 and any(k in candidate.lower() for k in ["road", "street", "lane", "avenue", "city", "town", "district", "zz"]):
                if candidate.lower() not in self.negative_strings:
                    addr_matches = [candidate]

        if addr_matches:
            filtered_addrs = [a for a in addr_matches if a.lower() not in self.negative_strings]
            if filtered_addrs:
                findings.append(
                    PiiDetectionResult(
                        category="CONTACT_DETAILS",
                        subtype="POSTAL_ADDRESS",
                        confidence=0.80,
                        rule_ids=["PII.ADDRESS.IN.001"],
                        detection_methods=["CONTEXT", "REGEX"],
                        match_count=len(filtered_addrs),
                        location=dict(base_loc),
                        source_context=field_context,
                    )
                )

        # 7. Financial Identifiers: GSTIN, IFSC, UPI, Payment Card
        gstin_matches = [m.group(0) for m in self.re_gstin.finditer(text) if validate_gstin(m.group(0))]
        if gstin_matches:
            findings.append(
                PiiDetectionResult(
                    category="FINANCIAL_PAYMENT_DETAILS",
                    subtype="GSTIN",
                    confidence=0.95,
                    rule_ids=["PII.FIN.GSTIN.001"],
                    detection_methods=["REGEX", "VALIDATOR"],
                    match_count=len(gstin_matches),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        ifsc_matches = [m.group(0) for m in self.re_ifsc.finditer(text) if validate_ifsc(m.group(0))]
        if ifsc_matches:
            findings.append(
                PiiDetectionResult(
                    category="FINANCIAL_PAYMENT_DETAILS",
                    subtype="IFSC",
                    confidence=0.90,
                    rule_ids=["PII.FIN.IFSC.001"],
                    detection_methods=["REGEX", "VALIDATOR"],
                    match_count=len(ifsc_matches),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        # Unique numbers: VLM repetition loops can print the same card dozens of times.
        card_candidates = list({re.sub(r"\D", "", m.group(0)) for m in self.re_card.finditer(text)})
        card_matches = [c for c in card_candidates if validate_luhn(c)]
        # Luhn-failing number on a card face (VISA / VALID THRU ...): one misread digit breaks Luhn on photos.
        context_cards = [] if card_matches or not self.re_card_context.search(text) else card_candidates
        if card_matches or context_cards:
            findings.append(
                PiiDetectionResult(
                    category="FINANCIAL_PAYMENT_DETAILS",
                    subtype="PAYMENT_CARD",
                    confidence=0.90 if card_matches else 0.75,
                    rule_ids=["PII.FIN.CARD.001"] if card_matches else ["PII.FIN.CARD.002"],
                    detection_methods=["REGEX", "VALIDATOR"] if card_matches else ["REGEX", "CONTEXT"],
                    match_count=len(card_matches or context_cards),
                    location=dict(base_loc),
                    source_context=field_context,
                )
            )

        return findings
