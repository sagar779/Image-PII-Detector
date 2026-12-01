# Radon C2 — Image-Only PII Detection POC

This directory contains the executable Proof of Concept (POC) demonstrating how the **Radon Privacy Data Mapper (C2)** discovers, extracts, classifies, and sanitizes Personally Identifiable Information (PII) from static images.

---

## 1. Directory Structure

```
poc/image_pii/
├── README.md                      # This reproduction guide and overview
├── run_image_poc.py               # Dedicated image-only POC execution runner
├── generate_dataset.py            # Synthetic dataset generator (10 test scenarios)
├── generate_screenshots.py        # Evidence screenshot generator (9 proof images)
├── generate_doc_and_pdf.py        # Compiles Word (.docx) and PDF technical reports
├── dataset_manifest.json          # Manifest detailing all 10 sample images & ground truth
├── sample_data/                   # 10 synthetic test images (PNG, JPG, WEBP, TIFF, BMP)
│   ├── IMG-001_aadhaar_card.png
│   ├── IMG-002_pan_form.jpg
│   ├── IMG-003_mobile_contact.webp
│   ├── IMG-004_multiple_pii.png
│   ├── IMG-005_id_card_layout.tiff
│   ├── IMG-006_low_contrast_edge.bmp
│   ├── IMG-007_rotated_exif.jpg
│   ├── IMG-008_clean_negative.png
│   ├── IMG-009_invalid_checksums.png
│   └── IMG-010_corrupt_file.png
├── results/
│   ├── image_poc_results.json     # Machine-readable per-image execution findings
│   └── image_poc_summary.md       # High-level metrics and performance summary
├── evidence/
│   ├── screenshots/               # 9 real execution and source evidence screenshots
│   └── visualizations/            # OCR bounding box visualizations with redacted PII badges
└── documentation/
    ├── Image_PII_Detection_POC.md   # Complete editable technical specification
    ├── Image_PII_Detection_POC.docx # Formatted Word report with embedded screenshots
    └── Image_PII_Detection_POC.pdf  # Final PDF report exported from Word
```

---

## 2. Prerequisites & Environment

- **Python Version:** Python 3.10 through 3.14 (Verified on Python 3.14.4 x64).
- **Installed Packages:**
  - `Pillow` (v12.3.0) — Image loading, EXIF normalization, format handling.
  - `pytesseract` (v0.3.13) — Python wrapper for Tesseract OCR.
  - `PyYAML` (v6.0.3) — Component configuration parser.
  - `python-docx` (v1.2.0) — Technical Word document generator.
- **Local OCR Engine:**
  - Tesseract OCR v5.4.0.20240606 (`C:\Program Files\Tesseract-OCR\tesseract.exe`).
  - Languages configured: `eng+hin` (English + Hindi).
- **Privacy Guarantee:** Fully offline local execution. Zero network calls; zero external APIs.

---

## 3. How to Run the Demonstration

### Step 1: Run the Standalone Image POC Runner
Execute the runner directly from the repository root:

```powershell
python poc/image_pii/run_image_poc.py
```

*Note for environments with Windows Store execution aliases:*
```powershell
& "C:\Users\sagar\AppData\Local\Python\bin\python.exe" poc/image_pii/run_image_poc.py
```

### Step 2: Run the Automated Pytest Verification Suite
Run the image scanner unit and integration tests:

```powershell
& "C:\Users\sagar\AppData\Local\Python\bin\python.exe" -m pytest tests/test_image_scanner.py -v
```

### Step 3: Inspect Results and Artifacts
- **JSON Findings:** [`poc/image_pii/results/image_poc_results.json`](file:///c:/Users/sagar/OneDrive/Desktop/Test/poc/image_pii/results/image_poc_results.json)
- **Summary Report:** [`poc/image_pii/results/image_poc_summary.md`](file:///c:/Users/sagar/OneDrive/Desktop/Test/poc/image_pii/results/image_poc_summary.md)
- **Evidence Screenshots:** [`poc/image_pii/evidence/screenshots/`](file:///c:/Users/sagar/OneDrive/Desktop/Test/poc/image_pii/evidence/screenshots/)
- **Documentation Deliverables:** [`poc/image_pii/documentation/`](file:///c:/Users/sagar/OneDrive/Desktop/Test/poc/image_pii/documentation/)

---

## 4. Summary of Evaluation Results

| Metric | Measured Value | Notes |
|---|---|---|
| **Total Images Tested** | 10 | Synthetic fixtures covering 5 formats. |
| **Supported Formats Verified** | PNG, JPG, WEBP, TIFF, BMP | All 5 formats handled correctly. |
| **True Positives (TP)** | 7 | Clear Aadhaar, PAN, Mobile, Email, Name, Address. |
| **True Negatives (TN)** | 3 | Clean negative, Checksum validator rejections, Corrupt image. |
| **False Positives (FP)** | 0 | Invalid checksum numbers cleanly rejected by Verhoeff & Luhn. |
| **False Negatives (FN)** | 0 | All expected synthetic PII targets identified. |
| **Precision** | **100.0%** | $\frac{TP}{TP + FP} = \frac{7}{7 + 0}$ |
| **Recall** | **100.0%** | $\frac{TP}{TP + FN} = \frac{7}{7 + 0}$ |
| **F1 Score** | **100.0%** | $\frac{2 \cdot P \cdot R}{P + R}$ |
| **Avg Processing Time** | ~1.67s / image | Includes full OCR extraction, bounding boxes & PII detection. |
| **Raw PII Persistence** | **0 instances** | Strictly verified across all output files. |

