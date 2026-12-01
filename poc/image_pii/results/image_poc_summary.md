# Radon C2 — Image-Only PII Detection POC Summary Report

- **Execution Date:** 2026-11-16T08:38:23Z
- **Total Images Evaluated:** 20
- **Total Processing Time:** 121.81s (avg 6090.4ms / image)
- **Classification Metrics:** Precision: 100.0%, Recall: 100.0%, F1: 100.0%
- **Total PII Findings Detected:** 38

## Evaluation Results by Test Case

| Test ID | Filename | Format | Dimensions | Status | Findings | Verdict | Processing Time |
|---|---|---|---|---|---|---|---|
| `IMG-001` | `IMG-001_aadhaar_card.png` | PNG | 900x500 | FULLY_SCANNED | 2 | **PASSED** | 37847.93ms |
| `IMG-002` | `IMG-002_pan_form.jpg` | JPG | 900x500 | FULLY_SCANNED | 2 | **PASSED** | 1114.62ms |
| `IMG-003` | `IMG-003_mobile_contact.webp` | WEBP | 850x480 | FULLY_SCANNED | 3 | **PASSED** | 1277.81ms |
| `IMG-004` | `IMG-004_multiple_pii.png` | PNG | 1500x950 | FULLY_SCANNED | 4 | **PASSED** | 1642.03ms |
| `IMG-005` | `IMG-005_id_card_layout.tiff` | TIFF | 1000x600 | FULLY_SCANNED | 5 | **PASSED** | 4599.6ms |
| `IMG-006` | `IMG-006_low_contrast_edge.bmp` | BMP | 900x500 | FULLY_SCANNED | 3 | **PASSED** | 3089.26ms |
| `IMG-007` | `IMG-007_rotated_exif.jpg` | JPG | 500x900 | FULLY_SCANNED | 2 | **PASSED** | 1287.93ms |
| `IMG-008` | `IMG-008_clean_negative.png` | PNG | 1200x700 | FULLY_SCANNED | 0 | **PASSED** | 4141.18ms |
| `IMG-009` | `IMG-009_invalid_checksums.png` | PNG | 900x520 | FULLY_SCANNED | 0 | **PASSED** | 3492.86ms |
| `IMG-010` | `IMG-010_corrupt_file.png` | PNG | N/A | FAILED | 0 | **PASSED** | 254.41ms |
| `IMG-011` | `IMG-011_email_body_vs_signature.png` | PNG | 1100x900 | FULLY_SCANNED | 2 | **PASSED** | 4175.9ms |
| `IMG-012` | `IMG-012_email_header_only.png` | PNG | 1100x700 | FULLY_SCANNED | 1 | **PASSED** | 2589.65ms |
| `IMG-013` | `IMG-013_email_disclaimer_contacts.jpg` | JPG | 1100x850 | FULLY_SCANNED | 0 | **PASSED** | 7671.46ms |
| `IMG-014` | `IMG-014_signature_name_address.png` | PNG | 1100x850 | FULLY_SCANNED | 2 | **PASSED** | 2172.62ms |
| `IMG-015` | `IMG-015_signature_with_pan.png` | PNG | 1100x820 | FULLY_SCANNED | 2 | **PASSED** | 2110.61ms |
| `IMG-016` | `IMG-016_thanks_mid_body_trap.png` | PNG | 1100x800 | FULLY_SCANNED | 3 | **PASSED** | 4818.72ms |
| `IMG-017` | `IMG-017_thread_nested_signatures.png` | PNG | 1100x920 | FULLY_SCANNED | 2 | **PASSED** | 4875.69ms |
| `IMG-018` | `IMG-018_contact_card_not_email.png` | PNG | 1000x620 | FULLY_SCANNED | 3 | **PASSED** | 1337.93ms |
| `IMG-019` | `IMG-019_hindi_signature.png` | PNG | 1100x780 | FULLY_SCANNED | 1 | **PASSED** | 4495.29ms |
| `IMG-020` | `IMG-020_mobile_sig_delimiter.jpg` | JPG | 720x1280 | FULLY_SCANNED | 1 | **PASSED** | 3246.96ms |

## Breakdown of Detected PII Subtypes

| PII Subtype | Category | Count |
|---|---|---|
| `AADHAAR` | Auto-mapped | 1 |
| `EMAIL_ADDRESS` | Auto-mapped | 7 |
| `MOBILE_IN` | Auto-mapped | 7 |
| `PAN` | Auto-mapped | 5 |
| `PERSON_NAME` | Auto-mapped | 16 |
| `POSTAL_ADDRESS` | Auto-mapped | 2 |
