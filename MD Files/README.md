# Privacy Data Mapper (C2) — Multi-Modal File PII Discovery

This repository implements the folder-based scanning capability for the **Radon Privacy Data Mapper (C2)** component according to the **Technical Design Specification v0.3** and **Integration Contract v2.0**.

The scanner discovers files recursively under customer-approved directory targets, determines formats via binary content signatures and extensions, routes each file to dedicated extraction pipelines, evaluates transient text through a common detection engine, and produces fully sanitized, machine-readable findings and reports without persisting raw personal data.

---

## Architecture & Implementation Status

### 1. Implemented & Verified Capabilities
- **Method 1: Image Scanning (OCR)**
  - Formats: PNG, JPG, JPEG, TIFF, BMP, WebP.
  - Features: Pixel-count and size limit enforcement, Pillow orientation correction (EXIF transpose), Tesseract OCR with bounding boxes, `OCR_NO_USABLE_TEXT` handling.
- **Method 2: Document Scanning**
  - Formats: DOCX, XLSX, PPTX, PDF, CSV, TSV, TXT.
  - Features: DOCX paragraphs, tables, headers, footers, and embedded image OCR; PPTX shapes, tables, and slide notes; PDF selectable text and scanned-page bitmap rendering + OCR (`pypdfium2` + Tesseract).
- **Method 3: Audio Scanning (Speech-to-Text)**
  - Formats: WAV, MP3, M4A, FLAC, OGG.
  - Features: Local offline Whisper transcription, segment timestamp preservation (`00:02.80 - 00:07.48`), audio duration limits, silence handling (`NO_USABLE_SPEECH` mapping to `PARTIALLY_SCANNED`).
- **Method 4: Video Scanning (Dual Visual & Audio Pipeline)**
  - Formats: MP4, MOV, MKV, AVI, WebM.
  - Features: FFmpeg frame extraction at configurable sample rates (default 1.0 fps), frame cap enforcement with explicit uninspected range recording (`00:02 - 00:10`), frame OCR, audio track extraction and Whisper transcription, dual timestamp mapping (`VISUAL_OCR` vs `AUDIO_TRANSCRIPTION`), ephemeral temporary directory cleanup.
- **Security & Integrity:**
  - **Zero Raw PII Persistence**: No raw PII, partial masks, or value digests anywhere in outputs, reports, or logs.
  - **Universal Path Sanitization**: Strips absolute host paths (`C:\Users\...`, `/home/...`), normalizes to `{TARGET_ROOT}/`, and tokenizes sensitive filenames (`{PERSON}`, `{IDENTIFIER}`, `{CONTACT}`, `{ACCOUNT}`, `{DATE}`).
  - **Spreadsheet Formula Injection Defense**: All untrusted strings written to Excel reports are escaped as text (`'`, preventing CSV/formula injection CWE-1236).
  - **Child-Process Security**: Parser subprocesses execute with sanitized environments (no secrets, tokens, or IPC handles) and network access disabled. Local Whisper weights are loaded offline from cache.
  - **Honest Status**: a file is only reported `NO_PII_DETECTED` when it was fully scanned; partial scans are `INCONCLUSIVE`, errors `SCAN_FAILED`.
  - **Sanitization Guard**: Production-grade verification of every report file before the run completes, checking for forbidden field names, seeded test values, sensitive value persistence (PAN, Aadhaar, card, email), and formula triggers.

### 2. Partially Supported / Heuristic Features
- **Legacy Word (`.doc`)**: Parsed via OLE compound document stream scraping (`WordDocument` stream) with dual UTF-16LE and ASCII text block extraction. Does not implement full Word binary FIB piece tables; marked with `extraction_method: "OLE_STREAM_HEURISTIC"`.
- **Legacy Excel (`.xls`)**: Parsed via `xlrd` 2.0.1 for legacy BIFF8 workbooks.

### 3. Pending / Future Scope
- **Microsoft Presidio Package Integration**: The current detection engine is a **custom regex and contextual rules engine inspired by Presidio architecture**, NOT Microsoft Presidio itself. Integrating the external `presidio-analyzer` package with spaCy NLP models is an optional future platform enhancement.
- **Distributed & Cloud Connectors**: Scanning cloud object stores (S3, Azure Blob) or database engines is handled via separate C2 connector plugins.

---

## Pinned Dependencies & Setup

See [`SETUP.md`](file:///c:/Users/sagar/OneDrive/Desktop/Test/SETUP.md) for full installation instructions:
- Python dependencies: [`requirements.txt`](file:///c:/Users/sagar/OneDrive/Desktop/Test/requirements.txt) (`pip install -r requirements.txt`).
- System binaries: Tesseract OCR (`winget install UB-Mannheim.TesseractOCR`) and FFmpeg (`winget install Gyan.FFmpeg.Essentials`).
- Offline Whisper model: `python -c "import whisper; whisper.load_model('tiny', download_root='~/.cache/whisper')"`

---

## Output Layout

Every run gets its own folder per customer; logs live in a separate root:

```
output_reports/<customer-slug>_<CUSTOMER-ID>/<RUN-YYYYMMDD-HHMMSS>/
  summary.json            run status, totals, PII by type, one line per file
  files/<file>.json       clean per-file result: status, PII found, policy exclusions, errors
  pdm_report.xlsx         spreadsheet report (formula-injection safe)
logs/<customer-slug>_<CUSTOMER-ID>/<RUN-ID>.log   full log (warnings, timings, errors)
```

Statuses: `PII_DETECTED`, `NO_PII_DETECTED` (fully scanned only), `INCONCLUSIVE` (partial / low-confidence OCR),
`SCAN_FAILED`, `NOT_SUPPORTED`. Run status: `PII_DETECTED`, `NO_PII_DETECTED`, or `INCOMPLETE`.

---

## Verification & Execution

### Running the Standalone Scanner
```powershell
# whole folder
py scan.py --customer "Acme Bank" --customer-id CUST001 --scan-root "poc\image_pii\Test_Data"
# single file
py scan.py --customer "Acme Bank" --customer-id CUST001 --scan-root "poc\image_pii\Test_Data\pan card.png"
```

### Running the Automated Test Suite
```powershell
python -m pytest -v
```

All 51 automated tests pass (`51 passed in 338s`).
