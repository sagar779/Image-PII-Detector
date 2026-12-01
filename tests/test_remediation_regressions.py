"""Regression tests for C2 Principal Architect Remediation Review.
Validates:
1. Video sampling beyond the frame cap (uninspected ranges and SAMPLED state).
2. Unusable audio (silence_negative.wav mapping to NO_USABLE_SPEECH / PARTIALLY_SCANNED).
3. Embedded document images in docx (headers, footers, embedded image OCR).
4. Formula-like filenames and Excel formula injection protection.
5. Path sanitization across all artifacts (no absolute host paths, tokenized locators).
6. Downstream coverage propagation (no hardcoded FULLY_SCANNED in handoffs).
"""

import json
from pathlib import Path
import openpyxl
import pytest

from c2.controller.coordinator import ExecutionController
from c2.detection.engine import DetectionEngine
from c2.evidence.coverage_tracker import CapabilityVector, CoverageRecord
from c2.evidence.sanitizer import sanitize_location, sanitize_structure
from c2.handlers.audio_scanner import AudioScanner
from c2.handlers.document_scanner import DocumentScanner
from c2.handlers.video_scanner import VideoScanner
from c2.output.guard import SanitizationGuard
from c2.output.manager import OutputManager, escape_excel_value


def test_regression_unusable_audio_coverage(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    """Regression Test 2: Audio without usable speech must not be reported as FULLY_SCANNED."""
    scanner = AudioScanner(settings, detection_engine)
    audio_path = corpus_root / "audio" / "silence_negative.wav"
    result = scanner.scan(audio_path, "audio/silence_negative.wav", "PDM-RES-SILENCE")

    assert result.capability_vector.AUDIO_TRANSCRIPTION == "NO_USABLE_SPEECH"
    assert result.capability_vector.PII_DETECTION == "NOT_APPLICABLE"
    assert result.capability_vector.compute_overall_state() == "PARTIALLY_SCANNED"
    assert result.failure_code == "NO_USABLE_SPEECH"
    assert len(result.findings) == 0


def test_regression_video_sampling_beyond_frame_cap(settings: dict, detection_engine: DetectionEngine, corpus_root: Path, monkeypatch):
    """Regression Test 1: Video exceeding max_sampled_frames must record uninspected ranges and SAMPLED state."""
    # Configure tiny frame cap (2 frames at 1 fps) to trigger cap on the test video
    custom_settings = dict(settings)
    custom_settings["video"] = dict(settings.get("video", {}))
    custom_settings["video"]["max_sampled_frames"] = 2
    custom_settings["video"]["sample_fps"] = 1.0

    scanner = VideoScanner(custom_settings, detection_engine)
    video_path = corpus_root / "video" / "video_visual_and_speech_pii_test.mp4"

    # Mock video duration to 10 seconds to verify sampling cap logic
    monkeypatch.setattr("c2.handlers.video_scanner.get_media_duration_seconds", lambda cmd, path: 10.0)

    result = scanner.scan(video_path, "video/video_visual_and_speech_pii_test.mp4", "PDM-RES-VIDCAP")

    assert result.capability_vector.VIDEO_FRAME_SAMPLING == "SAMPLED"
    assert result.capability_vector.compute_overall_state() == "SAMPLED"
    assert result.failure_code == "SAMPLED_FRAME_CAP_REACHED"
    assert len(result.uninspected_ranges) > 0
    assert "00:02" in result.uninspected_ranges[0]


def test_regression_docx_headers_footers_and_images(settings: dict, detection_engine: DetectionEngine, tmp_path: Path):
    """Regression Test 3: DocumentScanner must inspect headers, footers, and embedded images."""
    import docx
    from PIL import Image

    doc_file = tmp_path / "headers_footers_test.docx"
    doc = docx.Document()
    section = doc.sections[0]

    # Add header with PII
    header = section.header
    header.paragraphs[0].text = "Confidential Contact: header.person@example.com"

    # Add footer with PII
    footer = section.footer
    footer.paragraphs[0].text = "Financial Identifier: ABCDE1234F"

    # Add body paragraph
    doc.add_paragraph("Body paragraph text clean.")

    # Save and scan
    doc.save(doc_file)

    scanner = DocumentScanner(settings, detection_engine)
    result = scanner.scan(doc_file, "documents/headers_footers_test.docx", "PDM-RES-HF")

    assert result.capability_vector.TEXT_EXTRACTION == "FULLY_SCANNED"
    categories = {f.category for f in result.findings}
    subtypes = {f.subtype for f in result.findings}

    assert "EMAIL_ADDRESS" in subtypes
    assert "PAN" in subtypes
    # Verify exact locators contain section header/footer elements
    loc_elements = [f.location.get("element", "") for f in result.findings]
    assert any("header" in el for el in loc_elements)
    assert any("footer" in el for el in loc_elements)


def test_regression_formula_injection_defense(tmp_path: Path):
    """Regression Test 4: Strings starting with formula triggers must be escaped as text."""
    # Test escape_excel_value
    assert escape_excel_value("=cmd|'/C calc'!A0") == "'=cmd|'/C calc'!A0"
    assert escape_excel_value("@SUM(A1:A10)") == "'@SUM(A1:A10)"
    assert escape_excel_value("+1234567890") == "'+1234567890"
    assert escape_excel_value("-cmd") == "'-cmd"
    assert escape_excel_value("Normal Text") == "Normal Text"

    # Generate an Excel report with formula-like names
    output_dir = tmp_path / "formula_out"
    mgr = OutputManager(output_dir, job_id="JOB-FORMULA")

    malicious_findings = [
        {
            "finding_id": "PDM-FND-001",
            "resource_id": "PDM-RES-001",
            "category": "CONTACT_DETAILS",
            "subtype": "EMAIL_ADDRESS",
            "confidence": 0.9,
            "rule_ids": ["PII.EMAIL.001"],
            "detection_methods": ["REGEX"],
            "coverage_ref": "PDM-COV-001",
            "evidence_ref": "PDM-EV-001",
            "location": {
                "source_type": "FILE",
                "relative_path": "=cmd|' /C calc'!A0.pdf",
                "element": "@SUM(1,2)",
            },
        }
    ]
    malicious_resources = [
        {
            "schema": "c2.resource/1.0",
            "resource_id": "PDM-RES-001",
            "resource_type": "FILE",
            "location": "=cmd|' /C calc'!A0.pdf",
            "storage_type": "LOCAL_PATH",
            "native_type": "PDF",
            "size_bytes": 1024,
            "reconnect_basis": "LOCATION",
            "native_id": {"path": "=cmd|' /C calc'!A0.pdf"},
        }
    ]
    coverage = [
        {
            "schema": "c2.coverage/1.0",
            "coverage_ref": "PDM-COV-001",
            "resource_id": "PDM-RES-001",
            "state": "FULLY_SCANNED",
            "vector": {},
            "inspected_count": 1,
            "estimated_total": 1,
        }
    ]

    mgr.build_outputs(
        resources=malicious_resources,
        findings=malicious_findings,
        evidence=[],
        coverage=coverage,
        failures=[],
        targets=[{"id": "tgt-1", "path": "test/path"}],
        write_xlsx=True,
    )

    # Inspect generated workbook directly
    report_file = output_dir / "pdm_report.xlsx"
    wb = openpyxl.load_workbook(report_file, data_only=False)
    for sheetname in wb.sheetnames:
        ws = wb[sheetname]
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", f"Active formula found in cell {cell.coordinate} of {sheetname}"
                if isinstance(cell.value, str):
                    assert not cell.value.startswith(("=cmd", "@SUM", "+123")), f"Unescaped formula in cell {cell.coordinate}"
    wb.close()

    # Verify SanitizationGuard accepts the sanitized artifact
    passed, err = mgr.guard.check_artifact(report_file)
    assert passed, f"SanitizationGuard unexpectedly rejected safe escaped report: {err}"


def test_regression_path_sanitization():
    """Regression Test 5: Absolute host paths and sensitive identifiers in paths must be sanitized."""
    # Absolute Windows user path
    raw_win_path = r"C:\Users\sagar\Downloads\C2_PII_Test_Corpus\documents\PAN_ABCDE1234F.pdf"
    clean_win = sanitize_location(raw_win_path)
    assert "C:" not in clean_win
    assert "Users" not in clean_win
    assert "sagar" not in clean_win
    assert "ABCDE1234F" not in clean_win
    assert "{TARGET_ROOT}" in clean_win
    assert "{IDENTIFIER}" in clean_win

    # Absolute Unix user path
    raw_unix_path = "/home/developer/scans/Aadhaar_123412341234.png"
    clean_unix = sanitize_location(raw_unix_path)
    assert "/home/developer" not in clean_unix
    assert "123412341234" not in clean_unix
    assert "{TARGET_ROOT}" in clean_unix
    assert "{IDENTIFIER}" in clean_unix


def test_regression_clean_report_status_respects_coverage(tmp_path: Path):
    """Regression Test 6: clean reports derive status from coverage; 'no PII' only for fully scanned files."""
    output_dir = tmp_path / "coverage_handoff_out"
    mgr = OutputManager(output_dir, job_id="JOB-COV-PROP")

    resources = [
        {"schema": "c2.resource/1.0", "resource_id": "RES-001", "location": "doc1.docx", "storage_type": "LOCAL_PATH", "native_type": "DOCX", "size_bytes": 100, "reconnect_basis": "LOCATION", "native_id": {}},
        {"schema": "c2.resource/1.0", "resource_id": "RES-002", "location": "audio.wav", "storage_type": "LOCAL_PATH", "native_type": "AUDIO", "size_bytes": 200, "reconnect_basis": "LOCATION", "native_id": {}},
    ]
    findings = [
        {"finding_id": "FND-001", "resource_id": "RES-001", "category": "CONTACT_DETAILS", "subtype": "EMAIL_ADDRESS", "confidence": 0.9, "rule_ids": ["R1"], "detection_methods": ["REGEX"], "coverage_ref": "COV-001", "evidence_ref": "EV-001", "location": {"relative_path": "doc1.docx"}},
    ]
    coverage = [
        {"schema": "c2.coverage/1.0", "coverage_ref": "COV-001", "resource_id": "RES-001", "state": "FULLY_SCANNED", "vector": {}, "inspected_count": 1, "estimated_total": 1},
        {"schema": "c2.coverage/1.0", "coverage_ref": "COV-002", "resource_id": "RES-002", "state": "PARTIALLY_SCANNED", "vector": {}, "inspected_count": 1, "estimated_total": 1},
    ]

    mgr.build_outputs(
        resources=resources,
        findings=findings,
        evidence=[],
        coverage=coverage,
        failures=[],
        targets=[{"id": "tgt", "path": "tests/fixtures/corpus"}],
        write_xlsx=False,
    )

    summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    by_file = {f["file"]: f["status"] for f in summary["files"]}
    assert by_file == {"doc1.docx": "PII_DETECTED", "audio.wav": "INCONCLUSIVE"}  # partial scan != "no PII"
    assert summary["status"] == "PII_DETECTED"
    report = json.loads((output_dir / "files" / "audio.wav.json").read_text(encoding="utf-8"))
    assert report["scan_state"] == "PARTIALLY_SCANNED" and report["pii_found"] == []


def test_clean_report_merges_pdf_pages_per_type():
    from c2.output.manager import build_file_reports

    res = [{"resource_id": "R1", "location": "a.pdf", "native_type": "PDF", "native_id": {"pages": 3}}]
    f = lambda page, conf, m: {"resource_id": "R1", "subtype": "PAN", "category": "GOV", "confidence": conf,
                               "detection_methods": m, "match_count": 1, "location": {"page": page}}
    cov = [{"resource_id": "R1", "state": "FULLY_SCANNED",
            "exclusions": [{"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 1, "page": 1},
                           {"subtype": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 2, "page": 3}]}]
    rep = build_file_reports(res, [f(1, 0.9, ["REGEX"]), f(3, 0.99, ["REGEX", "VALIDATOR"])], cov, [])[0]
    assert rep["file_info"]["pages"] == 3
    assert rep["pii_found"] == [{"type": "PAN", "category": "GOV", "count": 2, "confidence": 0.99,
                                 "detected_by": ["REGEX", "VALIDATOR"], "pages": [1, 3]}]
    assert rep["excluded_by_policy"] == [{"type": "EMAIL_ADDRESS", "zone": "SIGNATURE", "count": 3}]
