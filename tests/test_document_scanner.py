"""Tests for Method 2 DocumentScanner."""

from pathlib import Path
from c2.handlers.document_scanner import DocumentScanner
from c2.detection.engine import DetectionEngine


def test_document_scanner_docx(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "staff_record_pii_test.docx"
    result = scanner.scan(doc_path, "documents/staff_record_pii_test.docx", "PDM-RES-010")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 3
    cats = {f.category for f in result.findings}
    assert "CONTACT_DETAILS" in cats
    assert "GOVERNMENT_OFFICIAL_IDENTIFIERS" in cats


def test_document_scanner_legacy_doc(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "legacy_staff_record_pii_test.doc"
    result = scanner.scan(doc_path, "documents/legacy_staff_record_pii_test.doc", "PDM-RES-011")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 3


def test_document_scanner_xlsx(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "synthetic_staff_workbook.xlsx"
    result = scanner.scan(doc_path, "documents/synthetic_staff_workbook.xlsx", "PDM-RES-012")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 5


def test_document_scanner_legacy_xls(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "legacy_staff_workbook_pii_test.xls"
    result = scanner.scan(doc_path, "documents/legacy_staff_workbook_pii_test.xls", "PDM-RES-013")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 5


def test_document_scanner_pptx(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "presentation_pii_test.pptx"
    result = scanner.scan(doc_path, "documents/presentation_pii_test.pptx", "PDM-RES-014")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 3


def test_document_scanner_selectable_pdf(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "selectable_text_pii_test.pdf"
    result = scanner.scan(doc_path, "documents/selectable_text_pii_test.pdf", "PDM-RES-015")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) >= 3


def test_document_scanner_scanned_pdf(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "documents" / "scanned_image_only_pii_test.pdf"
    result = scanner.scan(doc_path, "documents/scanned_image_only_pii_test.pdf", "PDM-RES-016")

    assert result.capability_vector.OCR == "FULLY_SCANNED"
    assert len(result.findings) >= 2


def test_document_scanner_csv_and_txt(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)

    csv_path = corpus_root / "documents" / "contacts_pii_test.csv"
    res_csv = scanner.scan(csv_path, "documents/contacts_pii_test.csv", "PDM-RES-017")
    assert len(res_csv.findings) >= 3

    txt_path = corpus_root / "documents" / "notes_pii_test.txt"
    res_txt = scanner.scan(txt_path, "documents/notes_pii_test.txt", "PDM-RES-018")
    assert len(res_txt.findings) >= 2


def test_document_scanner_clean_negative(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "negative_and_edge_cases" / "clean_negative.docx"
    result = scanner.scan(doc_path, "negative_and_edge_cases/clean_negative.docx", "PDM-RES-019")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    assert len(result.findings) == 0


def test_document_scanner_corrupt_docx(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    doc_path = corpus_root / "negative_and_edge_cases" / "corrupt_document.docx"
    result = scanner.scan(doc_path, "negative_and_edge_cases/corrupt_document.docx", "PDM-RES-020")

    assert result.failure_code == "CORRUPT_UNREADABLE"
    assert result.capability_vector.TEXT_EXTRACTION == "FAILED"


def test_scanned_pdf_without_tesseract_is_not_clean(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = DocumentScanner(settings, detection_engine)
    scanner.tesseract_cmd = "Z:/missing/tesseract.exe"
    doc_path = corpus_root / "documents" / "scanned_image_only_pii_test.pdf"
    result = scanner.scan(doc_path, "documents/scanned_image_only_pii_test.pdf", "PDM-RES-021")

    assert result.capability_vector.OCR == "FAILED"
    assert result.capability_vector.compute_overall_state() != "FULLY_SCANNED"
    assert result.failure_code == "OCR_PAGES_UNREAD"
    assert result.uninspected_ranges and result.inspected_count == 0


def test_pdf_email_signature_contacts_excluded(settings: dict, detection_engine: DetectionEngine, tmp_path: Path):
    from reportlab.pdfgen import canvas
    from tests.test_email_zones import EMAIL

    pdf = tmp_path / "email.pdf"
    c = canvas.Canvas(str(pdf))
    for i, line in enumerate(EMAIL.splitlines()):
        c.drawString(40, 800 - 14 * i, line)
    c.save()

    result = DocumentScanner(settings, detection_engine).scan(pdf, "email.pdf", "PDM-RES-022")
    found = {f.subtype for f in result.findings}
    assert "MOBILE_IN" in found and "PAN" in found
    assert "EMAIL_ADDRESS" not in found
    assert {("MOBILE_IN", "SIGNATURE")} <= {(e["subtype"], e["zone"]) for e in result.exclusions}
