"""Email header / signature / disclaimer exclusions (text-level, OCR-like input)."""

from c2.detection.email_zones import detect_with_exclusions, split_zones


def _run(engine, text, policy=None):
    findings, excl = detect_with_exclusions(engine, text, {"source_type": "IMAGE"}, policy)
    return {f.subtype for f in findings}, {(e["subtype"], e["zone"]) for e in excl}


EMAIL = """Reply Reply All Forward Delete Archive
From: Neha Kapoor <neha.kapoor@example.org>
Ce: Arjun Singh <arjun.singh@example.org>
Sent: Monday, 16 November 2026 10:42 AM

Hi team,
The vendor contact is Mr. Deepak Rao. You can reach him directly on +91 98450 12345 to collect the documents.

Regards,
Neha Kapoor
Senior Manager | Acme Corp
PAN: AFZPI4521K
M: +91 97390 55821
E: neha.kapoor@example.org
"""


def test_body_phone_kept_header_and_signature_contacts_excluded(detection_engine):
    found, excl = _run(detection_engine, EMAIL)
    assert "MOBILE_IN" in found              # body phone
    assert "EMAIL_ADDRESS" not in found      # only header/signature emails
    assert "PAN" in found                    # IDs inside a signature are still PII
    assert excl == {("EMAIL_ADDRESS", "HEADER"), ("EMAIL_ADDRESS", "SIGNATURE"), ("MOBILE_IN", "SIGNATURE")}


def test_thanks_mid_body_is_not_a_signature(detection_engine):
    text = """From: Pooja Menon <pooja.menon@example.org>
To: Support Team <support@example.org>
Hi team,
Thanks for the quick turnaround yesterday.
The customer asked us to call her on +91 99001 23456 or write to kavita.rao@example.org before Friday.
Thanks again,
Pooja
"""
    found, _ = _run(detection_engine, text)
    assert {"MOBILE_IN", "EMAIL_ADDRESS"} <= found


def test_disclaimer_contacts_excluded(detection_engine):
    text = """From: Compliance Desk <desk@example.com>
To: All Staff <all@example.com>
Dear colleagues, the report is now available on the intranet for everyone to read today.
Best regards,
Compliance Desk
CONFIDENTIALITY NOTICE: intended solely for the intended recipient. If you have received this email
in error contact privacy.office@example.com or call +91 98200 44556.
"""
    found, excl = _run(detection_engine, text)
    assert not found & {"EMAIL_ADDRESS", "MOBILE_IN"}
    assert {("EMAIL_ADDRESS", "DISCLAIMER"), ("MOBILE_IN", "DISCLAIMER")} <= excl


def test_signature_without_closing_word(detection_engine):
    text = """To: Security Desk
< Inbox
Please issue a gate pass for the maintenance crew arriving on Saturday morning today.
Vikas Nair | +91 90080 77665
vikas.nair@example.org
Sent from my iPhone
"""
    found, excl = _run(detection_engine, text)
    assert not found & {"EMAIL_ADDRESS", "MOBILE_IN"}
    assert ("MOBILE_IN", "SIGNATURE") in excl


def test_non_email_card_is_never_zoned(detection_engine):
    text = """EMPLOYEE CONTACT CARD
Employee Name: Farhan Sheikh
Mobile: +91 98330 22114
Email: farhan.sheikh@example.org
Regards,
HR Department
"""
    assert {z for z, _ in split_zones(text)} == {"BODY"}
    found, excl = _run(detection_engine, text)
    assert {"MOBILE_IN", "EMAIL_ADDRESS"} <= found and not excl


def test_body_contact_line_before_greeting_stays_body(detection_engine):
    text = """From: A <a@example.org>
To: B <b@example.org>
Hi,
Customer mobile: +91 97411 66778
"""
    found, _ = _run(detection_engine, text)
    assert "MOBILE_IN" in found


def test_policy_disabled_reports_everything(detection_engine):
    found, excl = _run(detection_engine, EMAIL, {"enabled": False})
    assert {"EMAIL_ADDRESS", "MOBILE_IN"} <= found and not excl


def test_closing_anchors_signature_with_long_address_and_dated_from_line():
    text = "\n".join([
        "Rahul Sharma <rahul.sharma@example.in> Tue, Jan 28, 2025 at 10:24 AM",
        "To: support@samplebank.in",
        "Cc: priya.sharma@example.in",
        "Hello Support Team,",
        "Phone Number: +91 98765 43210",
        "Best regards,",
        "Rahul Kumar Sharma",
        ": +91 98765 43210",
        "rahul.sharma@example.in",
        "Flat 402, Lakshmi Residency, Road No. 12, Banjara Hills, Hyderabad, Telangana 500034, India",
        "Employee ID: EB45827",
    ])
    zones = [z for z, _ in split_zones(text)]
    assert zones[0] == "HEADER"
    assert zones[4] == "BODY"
    assert zones[5:] == ["SIGNATURE"] * 6


def test_gmail_layout_with_sidebar_chrome_is_zoned():
    """Gmail: no From:/To: labels, and OCR merges sidebar text onto header lines."""
    text = "\n".join([
        "� Inbox 1,248",
        "yy Starred Ananya Reddy <ananya.reddy@example.in> Tue, 14 Jan 2025, 11:24AM ye OG i",
        "to verification@citybank.in",
        "@_ Snoozed ce: vijay.reddy@example.in",
        "EB Sent Dear City Bank India Verification Team,",
        "Le ey + Phone Number: +91 98490 11223",
        "Thank you for your support.",
        "Best regards,",
        "Ananya S. Reddy",
        "+91 98490 11223",
        "ananya.reddy@example.in",
    ])
    zones = [z for z, _ in split_zones(text)]
    assert zones[1:4] == ["HEADER"] * 3
    assert zones[4:7] == ["BODY"] * 3
    assert zones[7:] == ["SIGNATURE"] * 4


def test_body_prose_with_to_is_not_a_header():
    lines = ["Please send the forms to accounts@example.in by Friday.", "Hello team,"]
    assert [z for z, _ in split_zones("\n".join(lines))] == ["BODY", "BODY"]
