"""Synthetic email-screenshot images for signature / disclaimer / header PII exclusion tests.

Policy under test: in email HEADER, SIGNATURE and DISCLAIMER zones only EMAIL_ADDRESS and
MOBILE_IN are excluded; everything else (names, addresses, PAN, Aadhaar...) is still detected.
Non-email images get no exclusions. All data is fictional (example.org / example.com).

Hindi text avoids conjuncts / pre-base matra (Pillow here has no libraqm shaping).

Run from repo root:  py poc/image_pii/generate_email_dataset.py
Appends/updates IMG-011..IMG-020 in dataset_manifest.json (re-runnable).
"""

import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
OUT = HERE / "sample_data"
MANIFEST = HERE / "dataset_manifest.json"


def font(size, bold=False, hindi=False):
    names = ["Nirmala.ttc"] if hindi else (
        ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf", "calibri.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default()


STYLES = {  # name: (size, bold, hindi, color)
    "subj": (26, True, False, (20, 20, 20)),
    "hdr": (18, False, False, (90, 90, 90)),
    "b": (20, False, False, (25, 25, 25)),
    "bb": (20, True, False, (25, 25, 25)),
    "sig": (18, False, False, (60, 60, 60)),
    "disc": (13, False, False, (130, 130, 130)),
    "hi": (20, False, True, (25, 25, 25)),
    "quote": (19, False, False, (70, 70, 70)),
}


def render(path, size, lines, chrome=None, bg=(255, 255, 255), left=40, top=40, quality=None):
    """lines: list of (style, text). '' text = blank gap. Long lines wrap to image width."""
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    if chrome:
        top = chrome(d, size)
    y, maxw = top, size[0] - left - 30
    for style, text in lines:
        sz, bold, hindi, color = STYLES[style]
        hindi = hindi or any("ऀ" <= c <= "ॿ" for c in text)
        f = font(sz, bold, hindi)
        if not text:
            y += sz // 2 + 4
            continue
        x = left + (30 if style == "quote" else 0)
        if style == "quote":
            d.line([(left + 10, y), (left + 10, y + sz + 6)], fill=(180, 180, 180), width=3)
        words, cur = text.split(" "), ""
        for w in words:  # pixel-based word wrap
            trial = (cur + " " + w).strip()
            if d.textlength(trial, font=f) > maxw - (x - left) and cur:
                d.text((x, y), cur, fill=color, font=f)
                y += int(sz * 1.45)
                cur = w
            else:
                cur = trial
        d.text((x, y), cur, fill=color, font=f)
        y += int(sz * 1.45)
    assert y < size[1], f"{path.name}: content overflows ({y} > {size[1]})"
    if path.suffix == ".jpg":
        img.save(path, "JPEG", quality=quality or 92)
    else:
        img.save(path)


def outlook_chrome(d, size):
    d.rectangle([(0, 0), (size[0], 50)], fill=(0, 95, 184))
    d.text((20, 13), "Outlook  -  Inbox", fill=(255, 255, 255), font=font(18, True))
    d.rectangle([(0, 50), (size[0], 90)], fill=(243, 242, 241))
    d.text((20, 60), "Reply     Reply All     Forward     Delete     Archive", fill=(60, 60, 60), font=font(16))
    return 110


def gmail_chrome(d, size):
    d.rectangle([(0, 0), (size[0], 60)], fill=(246, 248, 252))
    d.text((20, 18), "Gmail", fill=(200, 60, 50), font=font(22, True))
    d.text((140, 20), "Search mail", fill=(120, 120, 120), font=font(16))
    d.ellipse([(40, 120), (90, 170)], fill=(52, 120, 220))
    return 80


def mobile_chrome(d, size):
    d.rectangle([(0, 0), (size[0], 40)], fill=(0, 0, 0))
    d.text((20, 10), "9:41", fill=(255, 255, 255), font=font(16, True))
    d.text((size[0] - 90, 10), "5G  82%", fill=(255, 255, 255), font=font(14))
    d.text((20, 55), "<  Inbox", fill=(0, 122, 255), font=font(18))
    return 100


DISCLAIMER = ("CONFIDENTIALITY NOTICE: This e-mail and any attachments are confidential and intended "
              "solely for the use of the intended recipient. If you have received this email in error, "
              "please notify the sender immediately and delete it. Any unauthorized use, disclosure or "
              "distribution is strictly prohibited.")

SAMPLES = []


def sample(test_id, fname, scenario, behavior, detect, excluded, not_detected=()):
    SAMPLES.append({
        "test_id": test_id, "filename": fname, "format": fname.rsplit(".", 1)[1].upper().replace("JPG", "JPEG"),
        "scenario": scenario,
        "expected_subtypes": list(detect),
        "expected_behavior": behavior,
        "expected_excluded": excluded,              # [{"subtype", "zone", "count"}]
        "expected_not_detected": list(not_detected),  # subtypes that must NOT appear in findings
        "test_group": "EMAIL_ZONE_EXCLUSION",
        "ground_truth_status": "VERIFIED_SYNTHETIC",
    })


def build():
    OUT.mkdir(parents=True, exist_ok=True)

    # IMG-011 Outlook: body phone kept; header + signature contacts excluded
    render(OUT / "IMG-011_email_body_vs_signature.png", (1100, 900), [
        ("subj", "RE: Vendor onboarding documents"),
        ("hdr", "From: Neha Kapoor <neha.kapoor@example.org>"),
        ("hdr", "To: Procurement Team <procurement@example.org>"),
        ("hdr", "Cc: Arjun Singh <arjun.singh@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 10:42 AM"), ("b", ""),
        ("b", "Hi team,"), ("b", ""),
        ("b", "The vendor contact for the onboarding is Mr. Deepak Rao. You can reach him directly "
              "on +91 98450 12345 to collect the pending KYC documents."), ("b", ""),
        ("b", "Regards,"),
        ("bb", "Neha Kapoor"),
        ("sig", "Senior Manager - Procurement | Acme Corp"),
        ("sig", "M: +91 97390 55821"),
        ("sig", "E: neha.kapoor@example.org"),
        ("sig", "www.example.org"),
    ], chrome=outlook_chrome)
    sample("IMG-011", "IMG-011_email_body_vs_signature.png",
           "Outlook email: phone in BODY must be detected; header emails and signature phone/email excluded",
           "POSITIVE_DETECTION", ["MOBILE_IN", "PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 3},
            {"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 1},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1}],
           ["EMAIL_ADDRESS"])

    # IMG-012 Gmail: header addresses only, no PII in body
    render(OUT / "IMG-012_email_header_only.png", (1100, 700), [
        ("subj", "Team lunch on Friday"), ("b", ""),
        ("bb", "Rohan Mehta <rohan.mehta@example.org>"),
        ("hdr", "to me, Sana <sana.qureshi@example.org>"),
        ("hdr", "cc: Office Admin <office.admin@example.org>"),
        ("hdr", "Nov 16, 2026, 11:05 AM"), ("b", ""),
        ("b", "Hi all,"),
        ("b", "We are planning a team lunch this Friday at 1 PM in the cafeteria. "
              "Please reply by Thursday if you can join."), ("b", ""),
        ("b", "Thanks,"),
        ("b", "Rohan"),
    ], chrome=gmail_chrome, left=110)
    sample("IMG-012", "IMG-012_email_header_only.png",
           "Gmail email: header addresses excluded; sender/recipient names still reported",
           "POSITIVE_DETECTION", ["PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 3}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # IMG-013 Disclaimer containing email + phone
    render(OUT / "IMG-013_email_disclaimer_contacts.jpg", (1100, 850), [
        ("subj", "Quarterly compliance report"),
        ("hdr", "From: Compliance Desk <compliance.desk@example.com>"),
        ("hdr", "To: All Staff <all.staff@example.com>"),
        ("hdr", "Sent: Monday, 16 November 2026 09:00 AM"), ("b", ""),
        ("b", "Dear colleagues,"),
        ("b", "The quarterly compliance report is now available on the intranet. Please complete "
              "the acknowledgement form by the end of this month."), ("b", ""),
        ("b", "Best regards,"),
        ("b", "Compliance Desk"), ("b", ""),
        ("disc", DISCLAIMER + " For queries about this notice contact privacy.office@example.com "
                 "or call +91 98200 44556."),
    ], chrome=outlook_chrome, quality=90)
    sample("IMG-013", "IMG-013_email_disclaimer_contacts.jpg",
           "Confidentiality notice (small font) containing an email and a mobile; both excluded",
           "NEGATIVE_AFTER_EXCLUSION", [],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 2},
            {"subtype": "EMAIL_ADDRESS", "zone": "DISCLAIMER", "count": 1},
            {"subtype": "MOBILE_IN", "zone": "DISCLAIMER", "count": 1}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # IMG-014 Signature with name, title, address, phone, email
    render(OUT / "IMG-014_signature_name_address.png", (1100, 850), [
        ("subj", "Site visit schedule"),
        ("hdr", "From: Ankit Joshi <ankit.joshi@example.org>"),
        ("hdr", "To: Facilities <facilities@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 03:15 PM"), ("b", ""),
        ("b", "Hello,"),
        ("b", "Sharing the site visit schedule for next week. Please confirm the parking passes."),
        ("b", ""),
        ("b", "Best regards,"),
        ("bb", "Ankit Joshi"),
        ("sig", "Senior Engineer, Acme Corp"),
        ("sig", "Address: 12 MG Road, Sector 5, Pune City 411001"),
        ("sig", "Mob: +91 99230 11223"),
        ("sig", "Email: ankit.joshi@example.org"),
    ], chrome=outlook_chrome)
    sample("IMG-014", "IMG-014_signature_name_address.png",
           "Signature with name, title, office address, phone, email: name + address still detected; "
           "phone/email excluded",
           "POSITIVE_DETECTION", ["PERSON_NAME", "POSTAL_ADDRESS"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 2},
            {"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 1},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # IMG-015 PAN inside signature
    render(OUT / "IMG-015_signature_with_pan.png", (1100, 820), [
        ("subj", "Invoice INV-2026-118"),
        ("hdr", "From: Suresh Iyer <suresh.iyer@example.org>"),
        ("hdr", "To: Accounts Payable <ap@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 12:20 PM"), ("b", ""),
        ("b", "Hi,"),
        ("b", "Please find the invoice attached for last month's consulting work."), ("b", ""),
        ("b", "Regards,"),
        ("bb", "Suresh Iyer"),
        ("sig", "Independent Consultant"),
        ("sig", "PAN: AFZPI4521K"),
        ("sig", "Ph: +91 90040 87654"),
        ("sig", "Email: suresh.iyer@example.org"),
    ], chrome=outlook_chrome)
    sample("IMG-015", "IMG-015_signature_with_pan.png",
           "PAN placed inside a signature block: PAN must still be detected; phone/email excluded",
           "POSITIVE_DETECTION", ["PAN", "PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 2},
            {"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 1},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # IMG-016 'Thanks' mid-body trap: body contacts after the word must stay detected
    render(OUT / "IMG-016_thanks_mid_body_trap.png", (1100, 800), [
        ("subj", "Customer callback request"),
        ("hdr", "From: Pooja Menon <pooja.menon@example.org>"),
        ("hdr", "To: Support Team <support@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 04:45 PM"), ("b", ""),
        ("b", "Hi team,"),
        ("b", "Thanks for the quick turnaround yesterday."),
        ("b", "The customer Kavita Rao asked us to call her on +91 99001 23456 or write to "
              "kavita.rao@example.org before Friday regarding the refund."), ("b", ""),
        ("b", "Thanks again,"),
        ("b", "Pooja"),
    ], chrome=outlook_chrome)
    sample("IMG-016", "IMG-016_thanks_mid_body_trap.png",
           "'Thanks' appears mid-body before customer contacts; body phone + email must be detected "
           "(must not be mistaken for a signature)",
           "POSITIVE_DETECTION", ["MOBILE_IN", "EMAIL_ADDRESS", "PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 2}])

    # IMG-017 Thread with nested signatures + PII in quoted body
    render(OUT / "IMG-017_thread_nested_signatures.png", (1100, 920), [
        ("subj", "RE: RE: Delivery address update"),
        ("hdr", "From: Meera Pillai <meera.pillai@example.org>"),
        ("hdr", "To: Logistics <logistics@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 05:10 PM"), ("b", ""),
        ("b", "Noted, we will update the dispatch system today."), ("b", ""),
        ("b", "Regards,"),
        ("bb", "Meera Pillai"),
        ("sig", "Logistics Lead | M: +91 98860 33445 | meera.pillai@example.org"), ("b", ""),
        ("quote", "From: Karan Malhotra <karan.malhotra@example.org>"),
        ("quote", "Sent: Monday, 16 November 2026 02:30 PM"),
        ("quote", "To: Meera Pillai <meera.pillai@example.org>"),
        ("quote", "Subject: RE: Delivery address update"), ("b", ""),
        ("quote", "The customer confirmed the new delivery contact number is +91 97411 66778."),
        ("b", ""),
        ("quote", "Thanks,"),
        ("quote", "Karan Malhotra"),
        ("quote", "Customer Success | Tel: +91 99450 88990"),
        ("quote", "karan.malhotra@example.org"), ("b", ""),
        ("quote", "From: Help Desk <helpdesk@example.org>"),
        ("quote", "Sent: Sunday, 15 November 2026 06:00 PM"),
        ("quote", "Subject: Delivery address update"), ("b", ""),
        ("quote", "A delivery address change was requested. Please verify with the customer."),
        ("b", ""),
        ("quote", "--"),
        ("quote", "Help Desk | +91 98765 10101 | helpdesk@example.org"),
    ], chrome=outlook_chrome)
    sample("IMG-017", "IMG-017_thread_nested_signatures.png",
           "3-message thread: every header and nested signature phone/email excluded; customer phone in "
           "a quoted BODY must still be detected",
           "POSITIVE_DETECTION", ["MOBILE_IN", "PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 5},
            {"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 3},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 3}],
           ["EMAIL_ADDRESS"])

    # IMG-018 Control: ID/contact card (not an email) -> nothing excluded
    def card_chrome(d, size):
        d.rectangle([(20, 20), (size[0] - 20, size[1] - 20)], outline=(30, 80, 160), width=3)
        d.rectangle([(size[0] - 230, 120), (size[0] - 60, 330)], outline=(150, 150, 150), width=2)
        d.text((size[0] - 195, 215), "[PHOTO]", fill=(150, 150, 150), font=font(18))
        return 50
    render(OUT / "IMG-018_contact_card_not_email.png", (1000, 620), [
        ("subj", "ACME CORP - EMPLOYEE EMERGENCY CONTACT CARD"), ("b", ""),
        ("b", "Employee Name: Farhan Sheikh"),
        ("b", "Department: Field Operations"),
        ("b", "Mobile: +91 98330 22114"),
        ("b", "Email: farhan.sheikh@example.org"),
        ("b", "Emergency Contact: +91 97020 55443"), ("b", ""),
        ("b", "Regards,"),
        ("b", "HR Department"),
    ], chrome=card_chrome, left=60)
    sample("IMG-018", "IMG-018_contact_card_not_email.png",
           "Control: ID/contact card (not an email) ending with 'Regards, HR'; phone + email must be "
           "detected, no exclusions",
           "POSITIVE_DETECTION", ["PERSON_NAME", "MOBILE_IN", "EMAIL_ADDRESS"], [])

    # IMG-019 Hindi closing signature
    render(OUT / "IMG-019_hindi_signature.png", (1100, 780), [
        ("subj", "बैठक की सूचना / Meeting notice"),
        ("hdr", "From: Amit Verma <amit.verma@example.org>"),
        ("hdr", "To: Regional Office <regional.office@example.org>"),
        ("hdr", "Sent: Monday, 16 November 2026 11:30 AM"), ("b", ""),
        ("b", "Hi team,"),
        ("hi", "कल सुबह 10 बजे बैठक होगी। कृपया समय पर आएँ।"),
        ("b", "Review meeting tomorrow at 10 AM. Please be on time."), ("b", ""),
        ("hi", "सादर,"),
        ("hi", "अमर नागर"),
        ("hi", "मोबाइल: +91 98111 22334"),
        ("sig", "Email: amit.verma@example.org"),
    ], chrome=outlook_chrome)
    sample("IMG-019", "IMG-019_hindi_signature.png",
           "Hindi closing (सादर) starts the signature; signature phone/email excluded; names still reported",
           "POSITIVE_DETECTION", ["PERSON_NAME"],
           [{"subtype": "EMAIL_ADDRESS", "zone": "HEADER", "count": 2},
            {"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 1},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # IMG-020 Mobile screenshot, '-- ' delimiter + 'Sent from my iPhone', no closing word
    render(OUT / "IMG-020_mobile_sig_delimiter.jpg", (720, 1280), [
        ("subj", "Gate pass for Saturday"), ("b", ""),
        ("bb", "Vikas Nair"),
        ("hdr", "To: Security Desk"),
        ("hdr", "Today at 8:12 AM"), ("b", ""),
        ("b", "Please issue a gate pass for the maintenance crew arriving on Saturday morning."),
        ("b", ""),
        ("b", "-- "),
        ("sig", "Vikas Nair | +91 90080 77665"),
        ("sig", "vikas.nair@example.org"), ("b", ""),
        ("sig", "Sent from my iPhone"),
    ], chrome=mobile_chrome, left=24, quality=88)
    sample("IMG-020", "IMG-020_mobile_sig_delimiter.jpg",
           "Mobile mail screenshot: signature marked only by '-- ' delimiter and 'Sent from my iPhone'; "
           "phone/email excluded; name still reported",
           "POSITIVE_DETECTION", ["PERSON_NAME"],
           [{"subtype": "MOBILE_IN", "zone": "SIGNATURE", "count": 1},
            {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1}],
           ["EMAIL_ADDRESS", "MOBILE_IN"])

    # Merge into manifest (replace same test_ids)
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ids = {s["test_id"] for s in SAMPLES}
    for s in SAMPLES:
        with Image.open(OUT / s["filename"]) as im:
            s["dimensions"] = f"{im.width}x{im.height}"
    m["samples"] = [s for s in m["samples"] if s["test_id"] not in ids] + SAMPLES
    m["sample_count"] = len(m["samples"])
    dist = {}
    for s in m["samples"]:
        dist[s["format"]] = dist.get(s["format"], 0) + 1
    m["format_distribution"] = dist
    MANIFEST.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Generated {len(SAMPLES)} email images; manifest now {m['sample_count']} samples.")


if __name__ == "__main__":
    build()
