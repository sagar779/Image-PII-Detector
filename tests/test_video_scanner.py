"""Tests for Method 4 VideoScanner."""

from pathlib import Path
from c2.handlers.video_scanner import VideoScanner
from c2.detection.engine import DetectionEngine


def test_video_scanner_mp4(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = VideoScanner(settings, detection_engine)
    video_path = corpus_root / "video" / "video_visual_and_speech_pii_test.mp4"
    result = scanner.scan(video_path, "video/video_visual_and_speech_pii_test.mp4", "PDM-RES-040")

    assert result.capability_vector.OCR == "FULLY_SCANNED"
    assert result.capability_vector.AUDIO_TRANSCRIPTION == "FULLY_SCANNED"
    assert result.capability_vector.VIDEO_FRAME_SAMPLING == "SAMPLED"

    # Must find both visual and audio branch findings
    paths = {f.location.get("detection_path") for f in result.findings}
    assert "VISUAL_OCR" in paths
    assert "AUDIO_TRANSCRIPTION" in paths

    # Check timestamps exist
    for f in result.findings:
        loc = f.location
        assert "timestamp" in loc or "time_range" in loc
