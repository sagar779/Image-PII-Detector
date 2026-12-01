# Implementation Plan & Remediation: Privacy Data Mapper (C2)
## Multi-Modal File Scanning: Image, Document, Audio, and Video PII Discovery

**Document Version:** 1.2.0 (Post-Architect Remediation Review)  
**Target Component:** Radon Component C2 (Privacy Data Mapper)  
**Specification Reference:** Radon C2 Privacy Data Mapper Technical Design v0.3 / Integration Contract v2.0  
**Project Root:** `c:\Users\sagar\OneDrive\Desktop\Test`  
**Approved Scan Root:** Configurable via `config/components/C2/approved_targets.yaml` / `C2_SCAN_ROOT` (defaults to repository-relative `tests/fixtures/corpus`)  

---

## 1. Executive Summary & Objective

The Privacy Data Mapper (C2) provides enterprise folder-based PII scanning across heterogeneous multi-modal files. The scanner recursively discovers supported files, enforces scope and security boundaries, dispatches files to specialized format handlers, runs transient extracted text through a common hybrid PII detection and classification engine, and produces fully sanitized, machine-readable findings and reports according to C2 output specifications (`c2.pdm/1.0`, `c2.handoff.c3/1.0`, `c2.handoff.c4/1.0`, `c2.handoff.c5/1.0`).

The implementation covers four core processing methods:
1. **Image scanning**: OCR using Tesseract and Pillow with bounding boxes and preprocessing.
2. **Document scanning**: Native parsing for Word (`.docx`, legacy `.doc`), Excel (`.xlsx`, legacy `.xls`), PowerPoint (`.pptx`), PDF (selectable text & scanned image OCR via `pypdf`/`pypdfium2`/`pytesseract`), CSV, TSV, and plain text.
3. **Audio scanning**: Speech-to-text via local Whisper model with FFmpeg decoding, retaining transient segment timestamps (`start_time`, `end_time`), silence detection, duration limits, and uninspected range tracking.
4. **Video scanning**: Dual visual-and-audio inspection using FFmpeg frame extraction at configurable sample rates (default 1 fps, capped at max frames), visual frame OCR, audio extraction, local Whisper transcription, and explicit uninspected range tracking when sampled.

All four methods strictly adhere to C2's core privacy invariant: **Zero Raw PII Persistence**. No raw PII, partial masks, value digests, hashes, or transient transcripts are ever written to output files, reports, logs, checkpoints, or error envelopes.

---

## 2. Architecture & Engine Clarification

### Custom Hybrid Detection Engine vs Microsoft Presidio
The PII detection system (`src/c2/detection/`) is a **custom lightweight regex and contextual validation engine** designed specifically for C2. It is *conceptually inspired* by Presidio's architecture (using entity recognizers, context word bonuses, negative signal penalties, confidence scoring, and checksum validators such as Verhoeff for Aadhaar and Luhn for payment cards). **It does not depend on or wrap the `presidio-analyzer` or `presidio-anonymizer` packages.**

### Architecture Layout
```
c2/
├── config/
│   └── components/C2/
│       ├── settings.yaml          # Limits, timeouts, concurrency, allowed types
│       ├── approved_targets.yaml  # Customer-approved target definitions (repository-relative)
│       └── rules/
│           ├── pii_rules.yaml     # 20 PII Categories, detectors, thresholds
│           ├── field_dictionary.yaml
│           └── exclusions.yaml    # Test exclusions (e.g. example.invalid)
├── src/c2/
│   ├── config/                    # Settings loader, scan context, policy evaluator
│   ├── scope/                     # Scope gate, path normalizer, identity resolver
│   ├── discovery/                 # Recursive file scanner, signature sniffer, dispatcher
│   ├── handlers/
│   │   ├── base.py                # Abstract file extraction handler interface with uninspected ranges
│   │   ├── image_scanner.py       # Method 1: Image OCR
│   │   ├── document_scanner.py    # Method 2: Document parser (Word, Excel, PPTX, PDF, CSV, TXT)
│   │   ├── audio_scanner.py       # Method 3: Audio transcription with duration limits
│   │   └── video_scanner.py       # Method 4: Video frame OCR + audio transcription with frame caps
│   ├── detection/                 # Custom hybrid detection engine (inspired by Presidio)
│   │   ├── engine.py              # Rule evaluator, context words, confidence scoring
│   │   ├── recognizers.py         # Pattern recognizers for 20 PII categories
│   │   └── validators.py          # Verhoeff (Aadhaar), PAN, GSTIN, IFSC, Luhn, etc.
│   ├── evidence/                  # Evidence Manager, Coverage Tracker, Token Sanitizer
│   ├── output/                    # Output Manager (ART-001 to ART-010, manifest.json, guard)
│   ├── controller/                # Execution controller, safe points, progress metrics
│   ├── utils/                     # Process security (environment cleaning, offline Whisper weights)
│   └── workers/                   # Bounded worker pools and back-pressure queues
└── tests/                         # 36 pytest test suites matching test corpus & expected results
```

---

## 3. Remediation Review Alignments

The following architectural and security remediations have been implemented and verified:

### Priority 1: Security & Correctness
1. **Universal Path & Location Sanitization**:
   - All absolute host paths (e.g., `C:\Users\...`) in resources, findings, evidence, failures, coverage, and handoffs are converted to relative target coordinates prefixed with `{TARGET_ROOT}/`.
   - Locators and paths undergo token sanitization replacing person names, email addresses, and phone numbers.
2. **Strengthened Sanitization Guard (`c2.output.guard`)**:
   - Production execution path is automatically seeded with all test corpus PII values and known patterns.
   - Comprehensive validation verifies: forbidden raw PII fields, seeded test-value leaks, unmasked PAN/Aadhaar/card/email persistence, host path leaks, and spreadsheet formula injection.
3. **Authoritative Coverage Propagation**:
   - Coverage states in `handoff_c3.jsonl`, `handoff_c4.jsonl`, and `handoff_c5.jsonl` reflect actual component coverage, eliminating hardcoded `FULLY_SCANNED`.
   - Unusable speech (e.g. `silence_negative.wav`) sets `AUDIO_TRANSCRIPTION: NO_USABLE_SPEECH` and maps authoritative overall state to `PARTIALLY_SCANNED`.
4. **Media Limits & Uninspected Ranges**:
   - Enforces configurable audio/video duration limits (30 min audio, 10 min video), max sampled frames (120 frames), and file size limits.
   - Files exceeding limits or using discrete sampling (1 fps) record explicit uninspected ranges (e.g., `00:02 - 00:10`) in `coverage.jsonl` and handoffs, marking overall state as `SAMPLED` or `PARTIALLY_SCANNED`.
5. **Document Scanner Alignments**:
   - Implemented DOCX headers, footers, and embedded image OCR extraction.
   - Implemented PPTX slide notes extraction.
   - Implemented dual UTF-16LE / ASCII text stream decoding for legacy `.doc` files.
6. **Child-Process Security Contract**:
   - `get_clean_subprocess_env()` strips sensitive credentials (`AWS_*`, `AZURE_*`, `TOKEN`, `PASSWORD`), IPC handles, and forces offline Whisper weights (`XDG_CACHE_HOME`).
   - Prevents network access for parsers.
7. **Excel Formula Injection Defense (CWE-1236)**:
   - All string values written to `pdm_report.xlsx` starting with `=`, `+`, `-`, `@`, `\t`, or `\r` are prepended with a single quote (`'`), forcing spreadsheet engines to treat them strictly as literal text.

### Priority 2: Reproducibility & Architecture
8. **Configurable & Self-Contained Corpus**:
   - The corpus is placed at `tests/fixtures/corpus`, making tests completely self-contained within the repository.
   - Environment variable `C2_SCAN_ROOT` enables running against arbitrary scan targets.
9. **Pinned Dependencies & Setup Documentation**:
   - `requirements.txt` pins all dependencies.
   - `SETUP.md` provides complete setup instructions for Python, Tesseract OCR, and FFmpeg.
10. **File Dispatcher Extension Enforcement**:
    - `FileDispatcher` validates extension against `allowed_extensions` before sniffing magic bytes; unsupported extensions are dispatched as `UNSUPPORTED`.
11. **Complete Artifact Inventory (ART-001 through ART-010)**:
    - `privacy_data_map.json` indexes all 10 canonical artifacts with valid file paths, schemas, sizes, and SHA-256 digests.

---

## 4. Feature Implementation Status Matrix

| Capability / Method | Feature Detail | Implementation Status | Method Used |
|---|---|---|---|
| **Method 1: Image** | OCR text extraction | **Implemented** | Tesseract OCR via Pillow |
| | Bounding box locators | **Implemented** | `image_to_data` pixel coordinates |
| | EXIF transpose & normalization | **Implemented** | Pillow EXIF orientation |
| | Degraded / Low-contrast OCR | **Implemented** | Image preprocessing + contrast scaling |
| **Method 2: Document** | DOCX body, tables | **Implemented** | `python-docx` |
| | DOCX headers & footers | **Implemented** | `python-docx` section headers/footers |
| | DOCX embedded images OCR | **Implemented** | Image part extraction + Tesseract |
| | XLSX multi-sheet & hidden sheets | **Implemented** | `openpyxl` |
| | Formula injection defense | **Implemented** | Text escaping with single quote |
| | PPTX shapes, tables, slide notes | **Implemented** | `python-pptx` |
| | PDF selectable text | **Implemented** | `pypdf` |
| | PDF scanned page OCR | **Implemented** | `pypdfium2` rasterization + Tesseract |
| | Legacy DOC (OLE Compound) | **Implemented** | `olefile` + dual UTF-16LE/ASCII decoding |
| | Legacy XLS | **Implemented** | `xlrd` |
| | CSV / TSV / TXT streaming | **Implemented** | Standard library streaming |
| | Encrypted / Corrupt handling | **Implemented** | Safe exception boundary to `failures.jsonl` |
| **Method 3: Audio** | Local Whisper transcription | **Implemented** | `openai-whisper` (base/tiny weights) |
| | Segment timestamp tracking | **Implemented** | `start_time` - `end_time` formatting |
| | Silence / no speech handling | **Implemented** | `NO_USABLE_SPEECH` -> `PARTIALLY_SCANNED` |
| | Duration & size limits | **Implemented** | ffprobe check + uninspected ranges |
| **Method 4: Video** | Dual visual + audio paths | **Implemented** | FFmpeg demuxing + Tesseract + Whisper |
| | 1 fps frame sampling | **Implemented** | Discrete frame extraction |
| | Frame cap & uninspected ranges | **Implemented** | Explicit timestamp range recording |
| | Temporary file disposal | **Implemented** | `tempfile.TemporaryDirectory` auto-cleanup |
| **Detection Engine** | 20 PII Categories | **Implemented** | Custom hybrid regex + context rules |
| | Checksum Validators | **Implemented** | Verhoeff (Aadhaar), Luhn (Cards), PAN, etc. |
| | Context Word Scoring | **Implemented** | Confidence adjustment (-0.2 to +0.3) |
| | Microsoft Presidio dependency | **Not Required** | Custom engine inspired by Presidio |
| **Security & Privacy** | Zero Raw PII Invariant | **Implemented** | Deterministic token replacements |
| | Formula Injection Defense | **Implemented** | Excel text prefix escaping |
| | Path Sanitization | **Implemented** | Universal `{TARGET_ROOT}/` mapping |
| | Subprocess Isolation | **Implemented** | Stripped credentials, offline models |
| | Sanitization Guard Verification | **Implemented** | Pre-manifest leak detection on all 10 artifacts |

---

## 5. Verification & Test Suite Summary

- **Total Automated Pytest Tests:** **36 passed (100%)**
- **Test Modules:**
  1. `tests/test_image_scanner.py`: Image OCR, bounding boxes, negative cases (4 tests)
  2. `tests/test_document_scanner.py`: DOCX, XLSX, PPTX, PDF, CSV, TXT, legacy DOC/XLS, corrupt files (11 tests)
  3. `tests/test_audio_scanner.py`: Audio STT, timestamps, silence handling (3 tests)
  4. `tests/test_video_scanner.py`: Dual visual/audio, frame OCR, STT (2 tests)
  5. `tests/test_c2_controller.py`: End-to-end orchestration, discovery, dispatcher, scope (4 tests)
  6. `tests/test_evidence_output.py`: Schema validation, ART-001 to ART-010, guard, manifest (6 tests)
  7. `tests/test_remediation_regressions.py`: Security regressions, formula injection, path sanitization, coverage propagation, seeded guard (6 tests)
- **Artifact Manifest Verification:** All 10 artifacts generated in `out/` match SHA-256 digests and file sizes in `out/manifest.json`.
- **Zero Raw PII Leakage:** Verified across all generated JSONL, JSON, and XLSX artifacts.
