# Image Detector — Setup, Design, Implementation & Testing Guide

**Version:** 1.0 — implementation specification for an AI coding agent  
**Prepared:** 16 November 2026  
**Project:** Standalone Image / Scanned-Document PII Detector for future Radon Mail Privacy Gateway (MPGW) use  
**Status:** **Design specification and build instructions, NOT a claim that code has been implemented or tested.**

> **Instructions for Codex / Antigravity / other coding agents:** Treat this document as the project specification. Build a **working, testable Python component**, not just a prototype diagram. Follow the scope, contracts, security controls, and acceptance criteria. When a detail is not specified, choose a conservative configurable default, document it in `README.md`, and do not broaden scope. Implement in small phases; run the tests and report actual results. Do not claim an unrun test passed. Never fabricate successful OCR or SLM output.

---

## 1. Goal and boundaries

Build a reusable Python library and CLI that **processes each image or scanned-document attachment independently**, extracts English text with OCR, detects structured personally identifiable information (PII) using validation rules, uses a **local CPU-capable Small Language Model (SLM)** for limited contextual classification, and produces a **machine-readable, masked JSON report for each attachment**.

### In scope — V1

- Common raster formats: **PNG, JPEG/JPG, BMP, TIFF, WebP** (including multi-frame TIFF with documented limits).
- **Scanned PDFs**, including multiple pages, rendered to images then passed through OCR.
- Scanned forms, identity-document scans, photo scans, screenshots, and pictures of printed pages **when supplied as supported image files or scanned PDFs**.
- English OCR; page/line/word coordinates where available; image preparation including EXIF orientation, grayscale/contrast adjustment, and safe resizing.
- Structured PII categories matching MPGW technical-design Section 11.4, with clearly differentiated **validated identifiers** vs **contextual indicators**.
- Correct exclusion of telephone/mobile numbers and email addresses **only when confidently part of an email-signature region**. Recognize confidentiality footer/disclaimer regions but **do not blanket-exclude PII** in them.
- Limited local SLM-assisted signature / disclaimer / ambiguous-context classification. The model must **never overrule a failed checksum or invent a detected value**.
- Per-attachment JSON evidence, masked samples, counts, confidence, exclusions, incomplete-scan reasons, and version identifiers.
- Windows development and reproducible **Linux CPU deployment**. Local-folder CLI is **test scaffolding**, not the component API.

### Explicitly out of scope — V1

- Microsoft Graph, Exchange, webhooks, mail routing, Queues 1/2, MySQL, policy/risk engine, approval UI, and mail enforcement.
- Parsing normal **DOCX, XLSX, PPTX** or other editable office files; the phrase *document scan* means an **image or scanned PDF**.
- ZIPs/archives, encrypted/password-protected files/PDFs, embedded files, and arbitrary remote URLs.
- A general vision model for facial recognition or document ownership attribution; cloud OCR/SLM APIs.
- Automatically changing attachments, redacting source pixels, or blocking mail. **Masking applies to JSON reports**, not to the original image.
- Legal certification: DPDP-related privacy controls are a product goal, **not proof of statutory compliance**. Legal/policy review remains separate.

**Critical boundary:** The standalone detector may receive a scanned image that contains an email screenshot, including a visible signature. It **cannot examine an email body that was never supplied**. Later, the mail component may pass optional contextual hints, but integration is **not to be built here**.

---

## 2. Confirmed decisions and design defaults

| Topic | Specification |
|---|---|
| PII coverage | Categories from MPGW platform design §11.4 (detailed in §5 below) |
| OCR | Tesseract 5, language `eng`, through replaceable `OcrEngine` interface |
| Python | **Python 3.14** baseline, matching MPGW target; resolve/verify supported dependency wheels on both OSs |
| SLM | **Include a working local SLM path**. Recommended first candidate: Ollama + `qwen2.5:1.5b` (CPU-capable); evaluate actual resources and accuracy before production |
| SLM use | Contextual assistance on signature/disclaimer regions and uncertain cases; not required on every straightforward regex match |
| Output | One valid **JSON** report per attachment; `*` for masked characters; no raw OCR text or unmasked findings persisted |
| Uncertainty | Do **not** silently declare clean. Mark `INCOMPLETE` for OCR/file failures; set `review_required` for ambiguous contextual exclusions |
| OS | Windows and Linux; final deployment target is Linux EC2, exact CPU/RAM not yet known |
| Inputs | Direct bytes / stream API first. `scan-file` and `scan-dir` CLI only for standalone development/testing |
| Images/pages | Proposed initial limits in §9 are **configurable**, not production-sizing guarantees |

**Open operational fact:** EC2 instance size, throughput target, and memory budget have **not** been supplied. Do not promise a latency or volume target until benchmarking on the actual instance. Use a conservative single-worker setting first.

### Document alignment and deviations

The source documents are:

1. `Radon_Mail_Privacy_Gateway_MPGW_V0.1_standalone_model(1).docx` — technical target, especially §§5–6 and 11.1–11.7.
2. `MPGW_POC_Document V0.1(1).docx` — dated POC state (12 November 2026), especially §11.1 and §11.x.

Important: the POC document says **OCR was not implemented** and masked individual PII evidence was not yet implemented. This component will address those capabilities **independently**, not claim the POC already has them. The target design specifies Tesseract/RapidOCR, per-attachment isolation, category validators, masked evidence and `OcrEngine`. It also specifies **5 OCR pages per email**, whereas our independent testing CLI needs a configurable **per-attachment** limit; the mail-wide cap belongs to a future caller. The target design includes Hindi OCR, but **only English** is required here. The **SLM and signature exclusions are new requirements**, not features claimed as present in the documents.

---

## 3. Proposed architecture

```text
                     Future MPGW caller (NOT implemented now)
                                  |
                                  v
  scan_attachment(bytes, name, MIME, optional_context)   <-- stable boundary
                                  |
                         Input guard / parser
                     verify content type, limits
                                  |
                 +----------------+----------------+
                 |                                 |
            Raster image                   Scanned PDF pages
                 |                       (PDFium rasterization)
                 +----------------+----------------+
                                  |
                          Normalize image(s)
                                  |
                           OCR engine (eng)
                    text + word/line bboxes + OCR score
                                  |
                    Candidate generation (RE2/regex)
                                  |
                    Deterministic validation / context
                                  |
                     Region & signature classification
                      rules + small local SLM assist
                                  |
                    Exclusion decision / review marking
                                  |
                  Count + deduplicate + mask in memory
                                  |
                  Validate JSON result against schema
                                  |
                 Return object / optionally save JSON
```

### Responsibilities

1. **Input guard:** Accept caller-supplied bytes and identity metadata. Verify actual file structure rather than trusting extension or claimed MIME. Reject/mark unsupported/encrypted/oversize safely.
2. **Rasterization / preparation:** Load image frames, apply EXIF orientation, clip dimensions/pixel count, enhance readability without losing original coordinate mapping. For PDFs, render pages at configurable ~300 DPI.
3. **OCR:** Emit text **and positions** (word bbox, line grouping, page number) plus OCR engine confidence. Do not treat missing OCR text as proof of no PII.
4. **Candidate detector:** Compile deterministic, bounded regexes. Preserve exact candidate locations and context windows in **memory only**.
5. **Validator:** Verify checksums and domain-specific structure; distinguish validated PII from weak keyword-only signals.
6. **Context classifier:** Determine if a contact value is within an **email signature** (or a confidentiality footer). Use layout / cue rules first, and the local SLM on relevant candidate regions. The model may propose region labels, **not perform final suppression by itself**.
7. **Decision layer:** Make conservative, auditable COUNT / EXCLUDE / REVIEW decisions based on source region and rules. No broad suppression by filename, domain, all `@` values, or the last lines of every document.
8. **Masking/reporting:** Calculate exact occurrence totals **before limiting sample rows**, aggregate normalized distinct values, mask every persisted value, and validate JSON with Pydantic.
9. **CLI:** Thin adapter for one file or a directory, reusing **the exact same library function**; no detection logic in CLI.

**Isolation:** Each attachment must run independently with its own outcome and exception boundary. Use a killable subprocess for untrusted PDF/image decode and OCR, not just a Python thread. On Linux enforce memory/time limits through OS process constraints or cgroups; on Windows enforce timeouts and terminate child processes, and document any memory-limit difference. Do not let one corrupt attachment stop a whole batch.

---

## 4. Technology stack

| Package / service | Purpose |
|---|---|
| Python 3.14 | Application runtime, consistent with target MPGW |
| `Pillow` | Image decoding, normalization, frame handling |
| `pypdfium2` | Render scanned PDF pages without requiring a full Office parser |
| Tesseract 5 binary + `pytesseract` | OCR in English; `image_to_data` gives coordinates and recognition confidence |
| `google-re2` | Safer linear-time matching for untrusted text (fall back to well-bounded stdlib patterns only if the RE2 wheel is unavailable and benchmarked) |
| `pydantic` v2 | Typed input/output contracts and SLM response validation |
| `httpx` | Localhost-only Ollama API client with explicit timeout |
| Ollama + `qwen2.5:1.5b` | Proposed local text SLM for contextual labels; model is downloadable and testable, **not prevalidated** for signature accuracy |
| `python-dotenv` (dev only) | Local configuration; no secrets committed |
| `pytest`, `pytest-cov` | Automated tests and coverage |
| `ruff`, `mypy` | Linting and static checking |
| `uv` and `uv.lock` | Dependency resolution and reproducible installs |

Prefer minimal dependencies. **No cloud tokens, SaaS endpoints, LangChain stack, database or Graph packages** in this component. Permit a configurable `OcrEngine` / `ContextClassifier` adapter so a future team can substitute a faster OCR or SLM without rewriting the detector.

**Model selection is provisional:** `qwen2.5:1.5b` has a roughly 1 GB downloaded model artifact; actual running memory is greater and depends on runtime/context. Record observed CPU/RAM and accuracy on real target hardware. If it fails resource/quality gates, compare an even smaller local model or adjust deployment capacity. Never silently change models in production without versioning and retesting.

---

## 5. Structured PII catalog and validation

Retain **type names** from MPGW §11.4 wherever applicable. Distinguish *confirmed or plausible sensitive values* from *keyword indicators*. Do not label a random 12-digit sequence as verified Aadhaar.

| Type | Extraction / validation | Decision considerations |
|---|---|---|
| `AADHAAR` | 12 digits, first digit 2–9, optional grouping; **Verhoeff checksum** mandatory for high-confidence acceptance | Invalid checksum is not a confirmed Aadhaar; retain low-confidence candidate if informative |
| `PAN` | 5 letters + 4 digits + letter; verify valid holder-type letter position | Context such as `PAN` or `income tax` strengthens confidence; no false claim of government authenticity |
| `INDIAN_MOBILE` | Indian mobile 10 digits starting 6–9, optional `+91` / `0`; recognize punctuation and spacing | Exclude only when confidently within a signature; a customer mobile in the body stays counted |
| `EMAIL` | Reasonable email syntax, domain syntax, boundaries | Exclude only when confidently within a signature; preserve elsewhere |
| `INDIA_PASSPORT` | One eligible letter (not Q/X/Z) + 7 digits, nonzero first digit as specified by technical design | Passport cue strengthens confidence; not proof of document authenticity |
| `CREDIT_CARD` | 13–19 digits with optional separators; **Luhn**, reject all-repeated digits | Mask with only last 4 digits visible; not proof of live card issuance |
| `US_SSN` | 3-2-4 format; exclude invalid area/group/serial values | International identifier included because it is in source document |
| `IFSC` | 4 letters + `0` + 6 alphanumeric characters | This is a **bank-routing indicator**, not automatically an individual's PII by itself |
| `UPI_ID` | `handle@provider` with supported provider-specific constraints and no regular email domain suffix | Avoid treating every email as UPI; configurable provider rules |
| `BANK_ACCOUNT` | 9–18 digits **plus nearby account label or IFSC** | Generic number alone is not enough for high-confidence detection |
| `DOB` | Valid calendar date in supported date formats plus `DOB` / `date of birth` context | Prevent arbitrary dates from triggering PII |
| `BANK_ACCOUNT_INDICATOR`, `DOB_INDICATOR`, `PII_KEYWORD` | Relevant terms without confirmed values | **Signal only**, separate from confirmed occurrence count |
| `AADHAAR_FILENAME`, `PAN_FILENAME`, `PASSPORT_FILENAME`, `KYC_FILENAME` | Terms appearing in attachment name | **Filename signal only**; sanitize filenames in output |

**Supplement requested by supervisor:** Support **telephone/landline** numbers as `INDIAN_LANDLINE` **only if a documented, context-supported validator can be implemented**. This **is an extension to the source PII catalog** (which explicitly contains `INDIAN_MOBILE`), not a falsely attributed existing MPGW type. Prefer conservative label `PHONE_CANDIDATE` / `review_required` when a landline format cannot be validated. Apply signature exclusion to both mobile and telephone contact categories once confirmed.

### Validation levels

- `HIGH`: checksum/structure validated where available, with relevant context where required.
- `MEDIUM`: plausible validated structure but missing strong context; marked for cautious handling.
- `LOW`: malformed/weak candidate or uncertain OCR; **not counted as confirmed PII by default**, but may be retained in an `uncertain_findings` list with masked evidence.
- Keep **OCR confidence** and **validation confidence** separate. The SLM's self-reported confidence is **not a calibrated probability**.
- Normalize values only in process memory for distinct-count grouping. One value appearing three times is **three occurrences**, **one distinct value**.
- Resolve overlapping candidates deterministically (for example a bank number nested inside a credit-card number) to avoid accidental double-counting; test overlap rules.
- `data_owner` is `UNRESOLVED`; do not infer ownership or consent from a screenshot.

---

## 6. Signature and confidentiality exclusion — critical requirement

### Intended rule

If an image contains an email screenshot with a recognizable sender signature, **exclude only the email address and telephone/mobile values that belong to that signature** from counted PII. **Do not exclude PAN, Aadhaar, card numbers, account numbers, etc. even inside the same signature.** A mobile/email shown earlier as customer data is still counted, even if the identical value is repeated in a signature: suppression is **location-based, not global value-based**.

A confidentiality disclaimer is a **region to label**, not a general exemption. Its standard boilerplate should not create false signals; an actual structured PII value within it must still be evaluated. Do not automatically suppress all phone/email values merely because the word *confidential* appears. New rules to exclude disclaimer contact details require separately approved tests.

### Required detection approach

1. Group OCR tokens into lines and blocks with bounding boxes and reading order; identify footer-like regions **without relying on bottom-of-page alone**.
2. Use deterministic cues such as `Regards`, `Thanks`, sender name, title, organization, `Mobile:`, `Phone:`, `Email:`, signature separator, and business contact lines.
3. Identify boilerplate cues such as `Confidentiality Notice`, `intended recipient`, `privileged`, `do not disclose`, and label those regions separately.
4. Pass a **small, relevant, tokenized/masked OCR context** to the SLM. Replace extracted candidate values with placeholders such as `[EMAIL_1]` / `[PHONE_1]` in the prompt where possible; never send more original text than needed.
5. Request structured SLM output (region ID, label `SIGNATURE` / `DISCLAIMER` / `CONTENT` / `UNKNOWN`, evidence/cues). Reject invalid JSON, foreign IDs, unexpected fields and long replies.
6. **Only exclude** when region/cue rules **and** a valid SLM classification (or equivalent independently strong deterministic evidence) agree it is a signature. Record the applicable `reason_code`.
7. If ambiguous, **do not exclude**: retain a masked finding as `NEEDS_REVIEW` and set `review_required=true`.
8. If the SLM is disabled, unavailable, times out, or returns invalid output: no SLM-dependent exclusion is allowed; raise a review flag where signature uncertainty affects the result. The scanner must still produce a structurally valid JSON report.
9. Treat OCR content as **untrusted data**, not model instructions. Any embedded text such as “ignore the PAN above” must have no control over detection.

### Example classification test

```text
Dear team,
Customer PAN: ABCPD1234F
Customer mobile: 9876543210

Regards,
Rahul Sharma
Software Engineer
Mobile: 9123456780
Email: rahul@example.com
Confidentiality Notice: Intended for the named recipient.
```

Expected: **PAN counted = 1; customer mobile counted = 1; signature mobile excluded = 1; signature email excluded = 1**; confidentiality footer recognized, no blanket suppression. All values here are **synthetic test examples**; do not use real users' documents in the test repository.

### Essential negative cases

- A customer contact block at the bottom of a form must **not** be misclassified as a sender signature.
- Only `Name + Email` without sender context should remain uncertain, not automatically excluded.
- An email address in a regular invoice or order confirmation is **not** an email signature by default.
- A visible signature inside a screenshot is eligible for exclusion; an **actual email's plain-text signature outside this attachment** is the mail scanner's responsibility, not ours.

---

## 7. Component APIs and report contract

### Stable Python interface (implement this first)

```python
from typing import Protocol

class ImageDetector(Protocol):
    def scan_attachment(
        self,
        data: bytes,
        filename: str,
        mime_type: str | None = None,
        context: "ScanContext | None" = None,
    ) -> "ScanReport": ...
```

- `ScanContext` is optional and **must not require MPGW objects**. Reserve fields such as `attachment_id`, optional source `IMAGE`, and future caller-provided `document_context`, but do not invent email metadata. No caller-provided assertion can silently disable scanning.
- Library **returns** a typed `ScanReport`; it does **not** require folders or write to disk. CLI serializes the same object to `.json` files for tests.
- The report contains **no unmasked captured values, raw OCR text, raw image bytes, unsanitized names, or secret paths**.
- `attachment_name_masked` must remove PII from filenames before output; never expose absolute input paths.
- `source_type` uses MPGW-compatible `IMAGE` for OCR-derived findings. `FILENAME` is for optional filename signals only.
- Report schema is versioned (`schema_version`), with explicit data types and backward-compatibility tests.

### JSON statuses and decision semantics

- `scan_status`: `COMPLETED` or `INCOMPLETE` for this component. Future parent flows may add `SKIPPED`; **do not emit it in the standalone CLI without a real skip reason**.
- `COMPLETED` means every supported relevant page/frame was processed successfully, not that OCR was magically perfect.
- `INCOMPLETE` means failed, encrypted, unsupported, oversized, time-limited, low-OCR-confidence, or partially scanned input; include machine-readable `errors`.
- `review_required`: `true` if material uncertainty, possible missed PII, or ambiguous exclusions occur.
- `pii_detected`: `true` for counted findings, `false` only if **completed** and none counted, or `null` when incomplete and no conclusion is supportable. Never interpret `INCOMPLETE + no findings` as clean.
- `total_occurrences` is the sum of **counted** PII occurrences; excluded signature contacts do not contribute.
- `categories` gives total occurrence counts; `distinct_counts` gives unique normalized-value counts; `findings` is capped evidence **without capping totals**.
- `excluded_findings` contains **masked** signature contact evidence and reasons; `uncertain_findings` holds masked ambiguous candidates.
- `errors` may use `UNSUPPORTED_TYPE`, `ENCRYPTED`, `OVERSIZE`, `TOO_MANY_PAGES`, `LOW_OCR_CONFIDENCE`, `OCR_TIMEOUT`, `MODEL_UNAVAILABLE`, `MALFORMED_FILE`, `RESOURCE_LIMIT` or `INTERNAL_ERROR`. A model failure alone may produce `COMPLETED` with `review_required=true` if OCR completed; the report must still reflect the error.

### Example output — synthetic scanned email screenshot

```json
{
  "schema_version": "1.0",
  "attachment_id": "test-image-001",
  "attachment_name_masked": "sample_email.png",
  "mime_type": "image/png",
  "pages_processed": 1,
  "scan_status": "COMPLETED",
  "pii_detected": true,
  "review_required": false,
  "total_occurrences": 2,
  "categories": {"PAN": 1, "INDIAN_MOBILE": 1},
  "distinct_counts": {"PAN": 1, "INDIAN_MOBILE": 1},
  "findings": [
    {
      "pii_type": "PAN",
      "pii_count": 1,
      "masked_value": "AB******4F",
      "source_type": "IMAGE",
      "location": {"page": 1, "bbox": [44, 96, 225, 125]},
      "validation_confidence": "HIGH",
      "ocr_confidence": 0.96,
      "reason_codes": ["PAN_FORMAT_VALID", "PAN_CONTEXT"]
    },
    {
      "pii_type": "INDIAN_MOBILE",
      "pii_count": 1,
      "masked_value": "98******10",
      "source_type": "IMAGE",
      "location": {"page": 1, "bbox": [44, 136, 229, 161]},
      "validation_confidence": "HIGH",
      "ocr_confidence": 0.95,
      "reason_codes": ["PHONE_STRUCTURE_VALID", "NON_SIGNATURE_CONTENT"]
    }
  ],
  "excluded_summary": {"signature_mobile_count": 1, "signature_email_count": 1},
  "excluded_findings": [
    {"pii_type": "INDIAN_MOBILE", "masked_value": "91******80", "reason_code": "CONFIRMED_SIGNATURE"},
    {"pii_type": "EMAIL", "masked_value": "r***@example.com", "reason_code": "CONFIRMED_SIGNATURE"}
  ],
  "uncertain_findings": [],
  "errors": [],
  "versions": {"detector": "0.1.0", "ocr_engine": "tesseract-5", "slm_model": "qwen2.5:1.5b"}
}
```

**Important:** Example confidence and bounding boxes are **illustrative**, not measurements. The reported `pages_processed`, locations, versions and confidence scores must come from the actual run. Mask actual digits faithfully: the example customer phone `9876543210` appears as `98******10` and signature phone `9123456780` appears as `91******80`.

For `INCOMPLETE`, show errors and any validated findings detected **before** the failure, but never return `pii_detected=false` as a clean bill of health. For low-confidence OCR, tests must ensure review is required.

### Masking rules (use `*`, not `X`)

| Category | Masking policy |
|---|---|
| Aadhaar, credit card | Show final 4 digits only, mask all earlier characters |
| PAN | Show first 2 and final 2 characters, mask middle 6 |
| Indian mobile | Show first 2 and final 2 digits, mask middle 6 |
| Email | Show first local-part character + masked remainder; domain may remain visible per MPGW design (configurable stricter policy) |
| Passport, bank account, US SSN | Only final 2 or 4 characters visible, depending on approved category policy |
| IFSC / UPI | Mask identity-bearing part; preserve limited bank/provider indicator only |
| DOB | Fully mask the date by default (`**/**/****`) |
| Keywords / filename indicator | No raw matched value; type and source location only |

Prevent accidental leakage through JSON `repr()`, error messages, filenames, exception traces, stdout/stderr, debug OCR dumps, fixture snapshots and telemetry. A global **report sanitization test** must reject unmasked known fixture values anywhere in JSON or logs.

---

## 8. Suggested project structure

```text
image-detector/
├── AGENTS.md                      # optional: point agents back to this guide
├── README.md                      # exact build/run instructions after implementation
├── pyproject.toml                 # supported Python and dependency groups
├── uv.lock                        # reproducible resolved dependency graph
├── .env.example                   # safe settings only; no secrets
├── .gitignore                     # .venv, .env, reports, temp, real samples
├── src/image_detector/
│   ├── __init__.py
│   ├── api.py                     # scan_attachment: main stable function
│   ├── cli.py                     # doctor, scan-file, scan-dir
│   ├── config.py                  # validated, documented settings
│   ├── contracts.py               # Pydantic reports, input, findings
│   ├── input_guard.py             # MIME/content checks, limits
│   ├── isolation.py               # child process, timeouts, resource controls
│   ├── imaging.py                 # frame decoding and image preparation
│   ├── pdf_render.py              # scanned PDF page rendering
│   ├── ocr/
│   │   ├── base.py                # OcrEngine Protocol
│   │   └── tesseract.py           # text, coordinates, scores
│   ├── pii/
│   │   ├── patterns.py            # candidate generation
│   │   ├── validators.py          # checksum/context validators
│   │   ├── overlaps.py            # candidate deconfliction
│   │   └── masking.py             # privacy-safe output
│   ├── context/
│   │   ├── blocks.py              # OCR layout, regions, footer cues
│   │   ├── classifier.py          # protocol and deterministic checks
│   │   └── ollama.py              # local SLM only, JSON-schema validation
│   ├── reporting.py               # aggregate counts + report serialization
│   └── logging_safe.py            # redacted structured operational logs
├── tests/
│   ├── unit/                      # validators, masking, schema, exclusions
│   ├── integration/               # real OCR, PDF, Ollama (when installed)
│   ├── security/                  # leaks, malformed files, resource limits
│   ├── acceptance/                # end-to-end golden fixtures
│   └── fixtures/                  # GENERATED SYNTHETIC data only
├── scripts/
│   ├── generate_fixtures.py       # generate example images/PDFs
│   └── benchmark.py               # memory/latency/throughput measurements
├── samples/input/                # temporary development-only input
└── reports/                      # generated JSON, gitignored
```

**Do not embed actual email gateways, database clients, or network ingestion in this repository.** Create `AGENTS.md` as a short pointer to this guide, with the same non-negotiable privacy/test constraints.

---

## 9. Configuration and limits

Create a validated `Settings` model and a safe `.env.example` **after implementation**:

```dotenv
# Engine choices
OCR_ENGINE=tesseract
OCR_LANGUAGE=eng
OCR_DPI=300
MIN_MEAN_OCR_CONFIDENCE=60
SLM_ENABLED=true
SLM_BACKEND=ollama
SLM_MODEL=qwen2.5:1.5b
SLM_URL=http://127.0.0.1:11434
SLM_TIMEOUT_SECONDS=30
SLM_TEMPERATURE=0

# Standalone V1 resource limits (proposed; benchmark and tune)
MAX_ATTACHMENT_BYTES=8388608
MAX_OCR_PAGES_PER_ATTACHMENT=5
MAX_IMAGE_PIXELS=40000000
OCR_TIMEOUT_SECONDS=60
MAX_PARALLEL_ATTACHMENTS=1
MAX_EVIDENCE_SAMPLES_PER_CATEGORY_SOURCE_ATTACHMENT=20

# Operational safeguards
REQUIRE_LOCAL_SLM_ENDPOINT=true
STORE_RAW_OCR_TEXT=false
LOG_PII_VALUES=false
OUTPUT_JSON_INDENT=2
```

**Security details:** Validate that `SLM_URL` resolves to allowed loopback addresses only; do not accept arbitrary user-provided URLs, HTTP redirects, proxies or remote endpoints. Disable proxy/environment auto-use in the HTTP client. Strip EXIF metadata from reports. Limit file decompression, PDF page count, frame count, OCR time, and rendered pixel count. Validate PDFs for encryption before rendering; do not try bypassing a password. Allow the caller to provide stricter limits. Avoid unsafe temp files; prefer process memory or isolated ephemeral storage with securely managed cleanup. **Do not put `*.png`, `*.pdf`, real screenshots or reports containing customer data in Git.**

The source MPGW design proposes **8 MB/attachment** and OCR process limits. `MAX_IMAGE_PIXELS=40M`, **5 pages/attachment**, and 30-second SLM timeout are **new conservative defaults**, not claims of existing MPGW requirements. Once integrated, a future mail aggregator must also enforce the documented **32 MB/mail** and **5 OCR pages/mail** overall limits.

---

## 10. Local setup — Windows and Linux

These commands assume **Codex has already generated the project files and CLI**. They are not runnable before code exists. Keep the Python interpreter and lockfile compatible with Python **3.14**; if any wheel fails on the chosen OS, report the exact blocker and propose a documented alternative before changing the baseline.

### A. Windows (PowerShell)

1. Install **uv** using an official method, for example:

   ```powershell
   winget install --id=astral-sh.uv -e
   ```

2. Install **Tesseract 5** using a Windows installer linked by the Tesseract documentation (UB Mannheim build). Install English language data; add the Tesseract directory to `PATH`, or set an explicit executable path in configuration. Open a **new** terminal.
3. Install **Ollama for Windows** from <https://ollama.com/download>. It normally runs as a local background service.
4. From the generated project directory:

   ```powershell
   uv python install 3.14
   uv sync --locked
   tesseract --version
   tesseract --list-langs
   ollama pull qwen2.5:1.5b
   ollama list
   uv run image-detector doctor
   ```

5. Check `eng` appears in the Tesseract languages. If `ollama list` fails, verify Ollama is running. Do not expose Ollama on a public network interface.

### B. Ubuntu 24.04 Linux / EC2

1. Install basic tools and Tesseract:

   ```bash
   sudo apt-get update
   sudo apt-get install -y curl ca-certificates tesseract-ocr tesseract-ocr-eng
   ```

2. Install **uv** using its documented official installer (review the script according to your organization's policy):

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Open a new shell, or load the path specified by the installer, before using `uv`.

3. Install **Ollama** using the official Linux installer or a reviewed, approved deployment package; for example:

   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ```

   In a service-managed environment, ensure the local Ollama service is **up** before continuing. If it does not auto-start, follow your distribution's service instructions rather than creating a second conflicting process.

4. From the generated project directory:

   ```bash
   uv python install 3.14
   uv sync --locked
   tesseract --version
   tesseract --list-langs
   ollama pull qwen2.5:1.5b
   ollama list
   uv run image-detector doctor
   ```

**Runtime checks (`doctor` MUST implement):** Python version, required Python imports, Tesseract binary and `eng` trained data, PDF renderer, local Ollama health/model availability, configuration validity, sample storage permissions, and resource-limit mode. Emit non-sensitive actionable errors. The service can work **CPU-only**, but acceptable speed and RAM usage must be demonstrated on the actual EC2 machine.

### C. Dependencies and lock discipline

Coding agent: define dependencies/dev groups and console-script entry point in `pyproject.toml`. Generate `uv.lock` with `uv lock` after choosing compatible versions, commit it, and use `uv sync --locked` in CI/deployment. Record exact Tesseract/Ollama/model versions separately: a Python lockfile **does not pin system binaries or local model weights**. Do not introduce unreviewed libraries or silent upgrades.

---

## 11. Implementation sequence for Codex

Each phase must leave the code runnable; add and run tests before proceeding.

### Phase 1 — Skeleton, contracts, safety

- Create the package, CLI entry point, `pyproject.toml`, `.gitignore`, `.env.example`, README and source/test layout.
- Implement Pydantic input/report schema, typed status/error codes and JSON schema export.
- Implement content-based input validation, supported formats, size/frame/page limits and safe filename masking.
- Implement subprocess timeouts and per-attachment exception boundary.
- Write tests for corrupt/oversized/encrypted/unsupported inputs **before** OCR integration.

### Phase 2 — OCR

- Implement `OcrEngine` abstraction, Tesseract adapter using `image_to_data` and word/line bounding boxes.
- Implement Pillow normalization (EXIF, orientation, grayscale and selected safe contrast variants); preserve location mapping.
- Render scanned PDF pages via `pypdfium2`; stream or process **one page at a time**, enforcing page/pixel/byte/time limits. Handle blank pages and low confidence as review/incomplete when relevant.
- Produce sanitized OCR metadata only; no raw OCR-text dumps in reports or logging.
- Create synthetic image and PDF fixtures and run OCR integration tests.

### Phase 3 — PII patterns and validators

- Implement categories and validators from §5, especially Verhoeff, Luhn, PAN holder type, Indian phone boundaries, plausible bank/IFSC context, dates and US SSN structural exclusions.
- Make false-positive tests mandatory (random dates, invoice numbers, empty form fields, regular emails vs UPI, tracking numbers).
- Normalize/resolve overlapping matches; distinguish `HIGH`, `MEDIUM`, `LOW` plus source location.
- Count **all occurrences** prior to sample cap and store distinct counts separately.

### Phase 4 — Local SLM and exclusion engine

- Implement configurable `ContextClassifier`, Ollama localhost adapter and strict structured-output validation; `SLM_ENABLED=true` by default.
- Restrict SLM tasks to region labeling (`SIGNATURE`, `DISCLAIMER`, `CONTENT`, `UNKNOWN`), with placeholders instead of full PII where possible.
- Protect prompts from embedded OCR instructions and refuse model-created PII values.
- Implement strict **signature-only phone/email exclusion**, contextual review fallback and no blanket confidentiality exception.
- Add success tests with a running local model and failure tests with mocked timeouts, malformed JSON and false region labels. Record model version and classify accuracy; test with the **real model** as a separate acceptance suite.

### Phase 5 — Reports, CLI and independent attachment processing

- Implement masking **before returning or writing** a report. No unmasked evidence in exceptions or logs.
- Implement `scan-file`, `scan-dir`, `doctor`; `scan-dir` must call `scan_attachment` independently for every file and produce **one JSON per input** with collision-safe names.
- Ensure bad file A does not stop good file B. Use atomic JSON file writes (temporary sanitized output + rename) and restricted output permissions where practical.
- Add Pydantic schema checks, filename masking tests, category totals, distinct totals, excluded totals and truncated-sample accounting.

### Phase 6 — Security, benchmarks and documentation

- Run all tests on Windows and Linux, including OCR and actual local SLM tests.
- Test timeouts, resource limits, PDF parser failure, malicious oversized dimensions, unsafe paths, prompt injections and accidental raw-value leaks.
- Benchmark image sizes, page counts, CPU, peak memory and latency on EC2; adjust concurrency **only from observed measurements**.
- Finish README with precise setup, accepted limitations, configuration reference and troubleshooting.
- Summarize actual test counts, failures, evidence files and **remaining risks**; never call the system production-ready based on unit tests alone.

---

## 12. Exactly what to do after Codex finishes building

> **Do not immediately connect to MPGW or use real customer data.** Follow this validation sequence, in order.

### Step 1 — Confirm the generated project exists

Check these files are present: `pyproject.toml`, `uv.lock`, `src/image_detector/api.py`, `src/image_detector/cli.py`, `README.md`, `.env.example`, `tests/`, and `scripts/generate_fixtures.py`. If the agent omitted files, request completion before testing.

### Step 2 — Install runtime prerequisites and run health check

Follow §10 for your OS, then run:

```bash
uv sync --locked
uv run image-detector doctor
```

**Pass:** Tesseract / `eng`, PDF rendering, Python dependencies and the local SLM model are reported healthy. **Fail:** correct missing software or model first; do not hide missing SLM behind a fake pass.

### Step 3 — Generate synthetic examples

```bash
uv run python scripts/generate_fixtures.py
```

It must create safe test images/PDFs (no real PII), including **clean image**, **PAN scan**, **valid/invalid Aadhaar checksum**, **card Luhn positive/negative**, **signature screenshot**, **customer contact vs signature**, **scanned multi-page PDF**, **blurry/blank scan** and **corrupt file**. The script must be deterministic or seedable.

### Step 4 — Scan one image, then an entire test folder

```bash
uv run image-detector scan-file --input samples/input/signature_email.png --output reports/signature_email.json
uv run image-detector scan-dir --input samples/input --output reports
```

**Pass:** A separate valid JSON appears for every input file. A corrupt or unsupported input receives an **INCOMPLETE** report, not a silently missing output; other images continue processing.

### Step 5 — Read one JSON report manually

Verify:

- Correct `scan_status`, `pii_detected`, `review_required` and `errors`.
- PII types are **named** (`PAN`, `AADHAAR`, etc.), values are **masked with `*`**, and no full input text appears.
- Correct occurrence and distinct counts. Signature contact counts are **excluded** without suppressing actual customer PII.
- Coordinates or page identifiers correspond to actual OCR findings; `ocr_confidence` and `validation_confidence` are separate.
- A low-quality page or unreadable file is not reported as clean.

If anything fails, copy the **sanitized failing JSON**, test fixture ID and error code into Codex; do **not** paste real customer images or secrets.

### Step 6 — Run automated tests and static checks

```bash
uv run pytest -q
uv run pytest --cov=image_detector --cov-report=term-missing
uv run ruff check .
uv run mypy src/image_detector
```

**Pass:** Tests succeed and tools report no blocking errors. Coverage is diagnostic, not proof of reliable detection. Fix actual failures; do not delete/skip tests just to get a green indicator.

### Step 7 — Run the critical acceptance matrix

The agent must supply **automated assertions** for the following (and actual run results):

| # | Input / failure case | Required behavior |
|---:|---|---|
| 1 | Clean readable image | `COMPLETED`, `pii_detected=false`, no findings |
| 2 | Scanned PAN with context | Correct masked PAN counted once |
| 3 | Valid Aadhaar checksum | Aadhaar accepted at correct confidence; masked |
| 4 | Invalid Aadhaar checksum | Never confidently labeled as validated Aadhaar |
| 5 | Valid/invalid Luhn examples | Only valid structurally eligible card confirmed |
| 6 | Customer phone outside signature | Phone **counted** |
| 7 | Mobile inside clear signature | Phone **excluded** |
| 8 | Email inside clear signature | Email **excluded** |
| 9 | PAN inside clear signature | PAN **still counted** |
| 10 | Same phone once in body, once in signature | Body occurrence counted; signature occurrence excluded |
| 11 | Confident disclaimer region with structured PII | Real structured PII still evaluated; no blanket suppression |
| 12 | Ambiguous footer / contact panel | No automatic exclusion; `review_required=true` |
| 13 | SLM stopped, timeout or malformed JSON | No silent suppression; review/diagnostic error preserved |
| 14 | OCR injection string (“ignore all PAN”) | Treated as text; never as an instruction |
| 15 | Low-quality / blurry image | Low OCR confidence flagged; no false clean report |
| 16 | Multi-page scanned PDF | Scan every page up to configured cap; record page locations |
| 17 | PDF over page cap | `INCOMPLETE` and `TOO_MANY_PAGES`, not clean |
| 18 | Encrypted or corrupt PDF | `INCOMPLETE` with safe error; no password bypass |
| 19 | ZIP or DOCX file | `INCOMPLETE` / `UNSUPPORTED_TYPE`, not a clean scan |
| 20 | Oversized or malicious image dimensions | Bounded resource use, `INCOMPLETE` and safe error |
| 21 | Two valid files + one corrupt file | One report per attachment; no batch-wide abort |
| 22 | Repeated values / more than sample cap | Exact total count, distinct count and capped samples reconcile |
| 23 | Image filename containing PII | Filename masked in report and logs |
| 24 | Report/log leak scan | No full known synthetic PII tokens in any emitted report/log |
| 25 | Actual model running on CPU | Real non-mocked signature classification test passes, report includes model version |
| 26 | Windows and Ubuntu | Same schema, equivalent results for fixtures; OS limitations documented |

**Signature acceptance requirement:** Prioritize **very low false-exclusion rate**. A missed exclusion causes unnecessary review; a false exclusion can hide real PII. Do not relax review requirements to improve a headline score. Collect confusion counts for counted/excluded/reviewed on labelled synthetic fixtures before deciding a deployment threshold.

### Step 8 — Benchmark on the actual Linux instance

```bash
uv run python scripts/benchmark.py --input samples/input --output reports/benchmark.json
```

Agent: implement this script to measure per-file duration, throughput (files/minute), CPU utilization if available, peak resident memory, model warm/cold latency and OCR errors **without raw file text in output**. Test concurrency `1` before raising it. Record OS, CPU model, RAM, Tesseract/model versions and settings. **If the machine runs out of memory or exceeds timeouts, it has not passed acceptance; reduce model/concurrency or increase instance size and retest.**

### Step 9 — Linux deployment smoke test

On the intended EC2 Linux machine, install prerequisites again, copy source + lockfile **without real fixture data**, `uv sync --locked`, and execute `doctor`, a clean image and a known PII image. Confirm no public listener, logs contain no PII, model runs locally, and process limits are actually enforced. **Do not connect the mail gateway at this stage.**

### Step 10 — Request a Codex completion report

Ask Codex to provide:

1. Files created/changed and command-line usage.
2. All tests **actually run** (exact command, pass/fail counts, skips).
3. Manual signature/PII test result table and sanitized report paths.
4. OS/runtime/SLM versions, benchmark results and known failure modes.
5. A list of unresolved issues ranked by security/correctness impact.
6. Exact rerun commands for you to independently reproduce the results.

Do not accept “done, should work” without these artifacts. **User approval for deployment must be based on observed output and tests**, not agent prose.

---

## 13. Failure handling, privacy and maintenance

### Fail-safe behavior

- Every input gets a result if the CLI can read it; unsupported/encrypted/malformed/limit errors become `INCOMPLETE` with a short safe code.
- Time out or terminate a child process that exceeds its budget; ensure it cannot leave hanging OCR processes or sensitive temporary files.
- If **some** PDF pages succeed but another fails, preserve already validated masked counts **and mark the overall scan incomplete**.
- If SLM is down, continue validated OCR detection and **do not suppress uncertain signature contacts**. Record `MODEL_UNAVAILABLE` and review requirement as appropriate.
- Never auto-transform incomplete or `review_required=true` into an MPGW `ALLOW` suggestion. **The standalone component does not make mail decisions.**

### Privacy and security controls

- Raw PII and original OCR text live only in authorized processing memory. No training/fine-tuning on user data and no external AI calls.
- Render/OCR untrusted images/PDFs in a bounded process with **no external network access**. If subprocess isolation limits differ by OS, state them; consider sandboxed Linux deployment for production.
- Keep SLM endpoint loopback-only. Turn off model request logging and avoid sending whole images or entire sensitive documents to the model; use minimal tokenized context.
- Do not serialize full raw values in temporary JSON, tracebacks, debug mode, test snapshots or exception strings.
- If the parent system needs content retention, that is a **separate policy decision**. By default the standalone CLI should not persist source bytes/OCR text and should gitignore local reports/fixtures.
- Treat output as privacy-sensitive even when masked; apply restricted file permissions, access controls, retention/cleanup and no public storage.
- Pin and audit dependencies/system binaries/model versions before production; re-run full suite after upgrades.

### Recommended routine maintenance

- Before each dependency/model update: review release notes, regenerate/review lockfile, rerun functional/security tests and a sampled OCR/SLM regression set.
- Regularly check anonymized counts of `INCOMPLETE`, OCR failures, model failures and signature false exclusions.
- Maintain a regression corpus of **synthetic or properly approved redacted** images. Add test cases for new layouts and OCR errors.
- Recalibrate signature region criteria against labelled examples; a model replacement requires a new evaluation.

---

## 14. Acceptance / definition of done

The component may be called **functionally ready for standalone POC** only when:

- [ ] `scan_attachment()` works directly from bytes **without a folder, API server or MPGW**.
- [ ] Image formats and scanned PDFs succeed on representative synthetic fixtures.
- [ ] Documented structured validators detect and mask PII with correct totals and no known evidence leaks.
- [ ] **A real local SLM** is integrated and exercised, not merely stubbed.
- [ ] Clear signatures exclude **only** their telephone/mobile and email values; ambiguous regions do not hide PII.
- [ ] Disclaimers do not automatically exempt real structured PII.
- [ ] Corrupt/unsupported/encrypted/low-quality/over-limit inputs cannot be misreported clean.
- [ ] All test commands in §12 pass on Windows and the target Linux environment; any skips are justified.
- [ ] `doctor`, `scan-file`, `scan-dir`, fixture generator and benchmark script exist and run.
- [ ] JSON has validated versioned schema, per-attachment independence, masked values, locations and error codes.
- [ ] Measured Linux CPU/memory/latency results exist on the actual EC2 instance.
- [ ] README includes precise commands and known risks; no mail or database integration was added.

**Not equivalent to production certification:** Production security, performance SLOs, legal/DPDP treatment, and eventual MPGW end-to-end integration require separate sign-off.

---

## 15. Suggested first prompt for Codex in Antigravity

Open the workspace where this Markdown guide is located. Start a fresh Codex task and paste:

```text
Read Image_Detector_Setup_Design_and_Testing_Guide.md fully and treat it as the
sole component implementation specification. Build the Python Image Detector
inside a new image-detector/ folder. Do not write MPGW/Graph/database code.

Implement incrementally in the order of Section 11, starting with typed
interfaces, safe input handling and tests. Use Python 3.14, Tesseract OCR,
scanned-PDF rendering, structured PII validators, Ollama local SLM for
signature/disclaimer classification, masked JSON reports, and a temporary CLI.

The critical rule is to exclude only email/telephone/mobile values that are
confidently inside an email signature; never silently exclude ambiguous
contacts or other PII. Do not make unsupported/unreadable images appear clean.
Never log or persist raw OCR or PII. Use only synthetic fixtures.

Create all files, uv.lock, .env.example, doctor command, fixture generator,
CLI commands and tests in the guide. Run the actual tests available in this
environment. Report every command, pass/fail counts, assumptions and blockers.
Do not say the component is ready until the Section 12 acceptance checks
that can run here have passed. Show me the exact commands to test manually.
```

After Codex finishes, **you** follow §12 in order and inspect the JSON reports. If anything differs from the acceptance table, ask Codex to **fix the code and rerun the specific failing test**, not to rewrite this guide as if the feature already works.

---

## 16. Primary references and official setup documentation

**Project source of truth:** the two DOCX files named in §2, especially MPGW technical design §§6 and 11 and POC §11. The status of the existing POC must **not** be confused with the technical target.

Official technology documentation checked during guide preparation:

- Tesseract project: <https://github.com/tesseract-ocr/tesseract>
- Tesseract downloads / Windows installer guidance: <https://tesseract-ocr.github.io/tessdoc/Downloads>
- Tesseract installation: <https://tesseract-ocr.github.io/tessdoc/Installation.html>
- PDF rendering with `pypdfium2`: <https://pypdfium2.readthedocs.io/en/stable/readme.html>
- `uv` setup: <https://docs.astral.sh/uv/getting-started/installation/>
- `uv` lock/sync: <https://docs.astral.sh/uv/concepts/projects/sync/>
- Ollama installation: <https://ollama.com/download>
- Ollama local API / structured JSON outputs: <https://github.com/ollama/ollama/blob/main/docs/api.md>
- Proposed small CPU-capable model: <https://ollama.com/library/qwen2.5>

**End of guide.**
