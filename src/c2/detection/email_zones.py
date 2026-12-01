"""Email zone splitter + contact-detail exclusions for OCR'd email screenshots.

Policy: in an email's HEADER (From/To/Cc...), SIGNATURE and DISCLAIMER (confidentiality
notice) zones, only the configured subtypes (default EMAIL_ADDRESS, MOBILE_IN) are excluded.
Everything else (names, addresses, PAN, Aadhaar, cards...) is still reported. Images that do
not look like an email are never zoned. Excluded matches are returned as sanitized counts
(subtype, zone, count) for the audit trail -- never values.

Line-based heuristics tuned on Tesseract output (e.g. 'Cc:' OCR'd as 'Ce:', '--' delimiters
and '|' quote bars that OCR drops or mangles). When unsure, a line stays BODY.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

HEADER, BODY, SIGNATURE, DISCLAIMER = "HEADER", "BODY", "SIGNATURE", "DISCLAIMER"

DEFAULT_POLICY = {
    "enabled": True,
    "zones": [HEADER, SIGNATURE, DISCLAIMER],
    "subtypes": ["EMAIL_ADDRESS", "MOBILE_IN"],
}

_QUOTE_PREFIX = re.compile(r"^[\s|>]+")
# Optional mail-client chrome OCR'd onto the start of a line (Gmail sidebar: "@_ Snoozed", "yy Starred").
_CHROME = r"^\W*(?:\S{1,10}\s+){0,3}?"
_HEADER_LABEL = re.compile(r"^\W*(from|to|cc|ce|bcc|sent|date|subject|reply-to)\s*:", re.I)
# Address label after sidebar chrome; requires an address so prose like "Note to: self" doesn't match.
_HEADER_LABEL_CHROME = re.compile(_CHROME + r"(from|to|cc|ce|bcc)\s*:\s*[^\s@]+@", re.I)
# Gmail recipient line: "to me" / "to someone@x.in" (no colon).
_GMAIL_TO = re.compile(_CHROME + r"to\s+(?:me\b|[^\s@]+@)", re.I)
# Gmail sender line: "Name <a@b.c>  Tue, 14 Jan 2025, 11:24 AM" (no "From:" label).
_SENDER_TIMESTAMP = re.compile(r"<[^<>\s]+@[^<>\s]+>.{0,40}?\b\d{1,2}:\d{2}\s*(?:[AP]M)?", re.I)
# "Name <a@b.c>", optionally with the mail UI's timestamp OCR'd onto the same line.
_NAME_ADDR_ONLY = re.compile(
    r"^\W*[A-Za-z .'\-]{0,60}<[^<>\s]+@[^<>\s]+>(?:\s+[\w ,]{0,40}\d{1,2}:\d{2}\s*(?:[AP]M)?)?\W*$", re.I
)
_MAIL_UI = re.compile(r"\b(reply all|forward|inbox)\b", re.I)
_SENT_FROM = re.compile(r"^\W*(sent from my|get outlook for)\b", re.I)
_CLOSING = re.compile(
    r"^\W*(?:best|kind|warm|warmest|with)?\s*(?:regards|thanks|thank you|many thanks|thanks again|"
    r"thanks (?:&|and) regards|sincerely|cheers|best|yours (?:truly|sincerely|faithfully)|"
    r"धन्यवाद|सादर|आभार)\W*$",
    re.I,
)
_DELIMITER = re.compile(r"^\s*(?:--|__+|—)\s*$")
_GREETING = re.compile(r"^\W*(?:hi|hello|hey|dear|greetings|good (?:morning|afternoon|evening)|नमस्ते)\b", re.I)
_DISCLAIMER = re.compile(
    r"intended (?:solely|only|recipient)|received this (?:e-?mail|message|communication) in error|"
    r"confidentiality notice|privileged and confidential|notify the sender|^\W*disclaimer\b",
    re.I,
)
_MAX_SIGNATURE_LINES = 12


def _is_header(line: str) -> bool:
    return bool(_header_kind(line) or _NAME_ADDR_ONLY.match(line))


def _header_kind(line: str) -> str | None:
    """'from' / 'to' / 'cc' / ... for a recognisable header line, else None."""
    m = _HEADER_LABEL.match(line) or _HEADER_LABEL_CHROME.match(line)
    if m:
        return {"ce": "cc"}.get(m.group(1).lower(), m.group(1).lower())
    if _GMAIL_TO.match(line):
        return "to"
    if _SENDER_TIMESTAMP.search(line):
        return "from"
    return None


def _is_prose(line: str) -> bool:
    words = line.split()
    return len(words) >= 12 or (len(words) >= 6 and line.rstrip().endswith((".", "?", "!")))


def is_email(lines: list[str]) -> bool:
    labels = {k for k in map(_header_kind, lines) if k}
    if not labels & {"from", "to"}:
        return False
    return len(labels) >= 2 or any(_MAIL_UI.search(ln) or _SENT_FROM.match(ln) for ln in lines)


def _mark_signature(lines: list[str], zones: list[str], start: int, end: int) -> None:
    """Walk up from the end of a message body; mark the trailing signature block."""
    # A closing line ("Best regards,") near the end anchors the signature: everything after it
    # is signature, even long lines such as a full postal address.
    tail = [i for i in range(start, end) if lines[i]][-(_MAX_SIGNATURE_LINES + 1):]
    for k in range(len(tail) - 2, -1, -1):
        after = [lines[i] for i in tail[k + 1:]]
        sentence = lambda s: len(s.split()) >= 6 and s.rstrip().endswith((".", "?", "!"))  # noqa: E731
        if _CLOSING.match(lines[tail[k]]) and not any(_GREETING.match(s) or sentence(s) for s in after):
            for i in tail[k:]:
                zones[i] = SIGNATURE
            return
    cand: list[int] = []
    found_start = False
    for i in range(end - 1, start - 1, -1):
        ln = lines[i]
        if not ln:
            continue
        if _SENT_FROM.match(ln):
            cand.append(i)
            continue
        if _CLOSING.match(ln) or _DELIMITER.match(ln):
            cand.append(i)
            found_start = True
            break
        if _GREETING.match(ln) or _is_prose(ln) or len(ln) > 90 or len(cand) >= _MAX_SIGNATURE_LINES:
            break
        cand.append(i)
    # Without a closing/delimiter, require a real block (2+ lines or 'a | b | c' layout).
    # ponytail: a body that ends in 2+ short contact lines with no greeting above them would be
    # mis-zoned; add a layout (OCR box) check if real data shows it.
    content = [i for i in cand if not _SENT_FROM.match(lines[i])]
    if found_start or len(content) >= 2 or any("|" in lines[i] for i in content):
        for i in cand:
            zones[i] = SIGNATURE


def split_zones(text: str) -> list[tuple[str, str]]:
    """Return (zone, line) for every OCR line. Non-email text is all BODY."""
    lines = [_QUOTE_PREFIX.sub("", ln).strip() for ln in text.splitlines()]
    if not is_email(lines):
        return [(BODY, ln) for ln in lines]

    zones = [HEADER if _is_header(ln) else BODY for ln in lines]

    # Message segments: each run of header lines (blank lines allowed inside) starts a new
    # message; its body runs until the next header run. Quoted replies get their own pass.
    seg_starts, prev = [], None
    for i, ln in enumerate(lines):
        if not ln:
            continue
        if zones[i] == HEADER and prev != HEADER:
            seg_starts.append(i)
        prev = zones[i]
    # Text before the first header (UI chrome, subject line) stays BODY.
    for s, e in zip(seg_starts, seg_starts[1:] + [len(lines)]):
        body_start = s
        while body_start < e and (zones[body_start] == HEADER or not lines[body_start]):
            body_start += 1
        body_end = e
        for i in range(body_start, e):
            if lines[i] and _DISCLAIMER.search(lines[i]):
                for j in range(i, e):
                    zones[j] = DISCLAIMER
                body_end = i
                break
        _mark_signature(lines, zones, body_start, body_end)

    return list(zip(zones, lines))


def detect_with_exclusions(
    engine: Any,
    text: str,
    base_location: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Run the detection engine per zone; drop policy subtypes in excluded zones.
    Returns (findings merged per subtype, sanitized exclusion records)."""
    policy = {**DEFAULT_POLICY, **(policy or {})}
    if not policy["enabled"]:
        return engine.detect(text, base_location=base_location), []

    by_zone: dict[str, list[str]] = defaultdict(list)
    for zone, line in split_zones(text):
        by_zone[zone].append(line)

    merged: dict[str, Any] = {}
    excluded: dict[tuple[str, str], int] = defaultdict(int)
    for zone, zone_lines in by_zone.items():
        for f in engine.detect("\n".join(zone_lines), base_location=base_location):
            if zone in policy["zones"] and f.subtype in policy["subtypes"]:
                excluded[(f.subtype, zone)] += f.match_count
            elif f.subtype in merged:
                kept = merged[f.subtype]
                kept.match_count += f.match_count
                kept.confidence = max(kept.confidence, f.confidence)
            else:
                merged[f.subtype] = f

    exclusions = [
        {"subtype": st, "zone": z, "reason": f"EMAIL_{z}", "count": n}
        for (st, z), n in sorted(excluded.items())
    ]
    return list(merged.values()), exclusions
