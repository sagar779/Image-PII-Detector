# C2 PII Test Corpus (Synthetic Data Only)

This folder contains fabricated fixtures for testing the Privacy Data Mapper (C2). It does not contain real customer records or real identity documents. The email domain `example.invalid` is intentionally reserved for invalid/test use. Identifier strings are synthetic pattern fixtures, not asserted to be valid government identifiers.

## Folder contents
- `images/`: readable, degraded and negative image fixtures.
- `documents/`: DOCX/DOC, XLSX/XLS, PPTX, text, CSV, searchable PDF and scanned image-only PDF.
- `audio/`: generated WAV/MP3 speech fixtures and silence.
- `video/`: MP4 containing synthetic visible text and generated speech.
- `negative_and_edge_cases/`: a negative document, malformed DOCX and unsupported binary.
- `expected_results.csv`: categories/locations and negative/failure expectations; the manifest intentionally omits literal test values.

## How to test
1. Extract this archive.
2. Configure the extracted `C2_PII_Test_Corpus` directory as the approved `SCAN_ROOT` or approved C2 path target.
3. Keep output outside this folder so future scans do not scan generated reports.
4. With the current C2 v0.3 design, start with image and document tests. Actual parser/OCR libraries still need to be selected and packaged.
5. Audio and video fixtures require the proposed FFmpeg + local Whisper pipeline and corresponding C2 configuration/output-locator extensions. Until those handlers are implemented, the component should report unsupported/uninspected coverage, not a successful no-PII result.
6. Compare actual categories and source locations with `expected_results.csv`. Evaluate extraction/transcription quality separately from the common detector.
7. Inspect logs, checkpoints, temporary storage and output artifacts for raw PII leakage.

## Caveats
- Pattern-like identifier fixtures exercise recognizers; they are not asserted to be valid identity numbers.
- Speech transcription varies by model/version, language and preprocessing.
- `image_low_quality_edge.png` is intentionally degraded.
- `scanned_image_only_pii_test.pdf` requires OCR.
- `corrupt_document.docx` is intentionally malformed.
- A missed PII finding in a sampled or failed inspection is not proof that a file is PII-free.

For isolated development and QA only.
