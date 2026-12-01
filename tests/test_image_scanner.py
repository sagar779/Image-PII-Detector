"""Tests for Method 1 ImageScanner."""

from pathlib import Path
from c2.handlers.image_scanner import ImageScanner
from c2.detection.engine import DetectionEngine


def test_image_scanner_positive_png(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = ImageScanner(settings, detection_engine)
    img_path = corpus_root / "images" / "image_pii_test.png"
    result = scanner.scan(img_path, "images/image_pii_test.png", "PDM-RES-001")

    assert result.capability_vector.OCR == "FULLY_SCANNED"
    assert len(result.findings) >= 2
    cats = {f.category for f in result.findings}
    assert "CONTACT_DETAILS" in cats
    assert "GOVERNMENT_OFFICIAL_IDENTIFIERS" in cats


def test_image_scanner_positive_jpg(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = ImageScanner(settings, detection_engine)
    img_path = corpus_root / "images" / "image_pii_test.jpg"
    result = scanner.scan(img_path, "images/image_pii_test.jpg", "PDM-RES-002")

    assert result.capability_vector.OCR == "FULLY_SCANNED"
    assert len(result.findings) >= 2


def test_image_scanner_clean_negative(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = ImageScanner(settings, detection_engine)
    img_path = corpus_root / "images" / "image_clean_negative.png"
    result = scanner.scan(img_path, "images/image_clean_negative.png", "PDM-RES-003")

    assert result.capability_vector.OCR == "FULLY_SCANNED"
    assert len(result.findings) == 0  # Clean negative produces 0 findings


def test_image_scanner_low_quality_edge(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = ImageScanner(settings, detection_engine)
    img_path = corpus_root / "images" / "image_low_quality_edge.png"
    result = scanner.scan(img_path, "images/image_low_quality_edge.png", "PDM-RES-004")

    assert result.capability_vector.OCR in ("FULLY_SCANNED", "OCR_NO_USABLE_TEXT")


def test_vlm_fallback_used_when_ocr_finds_nothing(settings, detection_engine, tmp_path, monkeypatch):
    """Blank image -> Tesseract empty -> VLM text is run through the normal regex/checksum engine."""
    from PIL import Image
    import c2.handlers.image_scanner as mod

    monkeypatch.setattr(mod, "vlm_transcribe", lambda img, cfg: "Email: asha.rao@example.org")
    img_path = tmp_path / "blank.png"
    Image.new("RGB", (400, 200), "white").save(img_path)
    cfg = {**settings, "vlm": {**settings.get("vlm", {}), "enabled": True}}
    result = ImageScanner(cfg, detection_engine).scan(img_path, "blank.png", "PDM-RES-VLM")

    assert result.metadata["ocr_engine"] == "VLM_OCR"
    assert {f.subtype for f in result.findings} == {"EMAIL_ADDRESS"}


def test_vlm_refuses_non_local_url():
    import pytest
    from PIL import Image
    from c2.handlers.image_scanner import vlm_transcribe

    with pytest.raises(ValueError):
        vlm_transcribe(Image.new("RGB", (10, 10)), {"ollama_url": "http://example.com:11434"})


def test_ocr_confidence_counts_only_real_words():
    from c2.handlers.image_scanner import ocr_confidence
    data = {"text": ["AIVPU0924A", "ee", "Hari", "", "|"], "conf": ["91", "30", "40", "-1", "95"]}
    good, mean = ocr_confidence(data)
    assert good == 1 and mean == 65.5  # "ee", "", "|" ignored (<3 alnum chars)


def test_unread_image_is_never_clean(settings, detection_engine, tmp_path):
    """Oversized image is not read: its overall state must be FAILED, so the file is never NO_PII_DETECTED."""
    from PIL import Image

    from c2.handlers.image_scanner import ImageScanner
    from c2.output.manager import file_status

    img = tmp_path / "big.png"
    Image.new("RGB", (200, 200), "white").save(img)
    scanner = ImageScanner({**settings, "ocr": {**settings.get("ocr", {}), "max_pixels": 100}}, detection_engine)
    res = scanner.scan(img, "big.png", "PDM-RES-000001")
    assert res.failure_code == "OCR_LIMIT_EXCEEDED"
    state = res.capability_vector.compute_overall_state()
    assert state == "FAILED"
    assert file_status(False, state) == "SCAN_FAILED"
