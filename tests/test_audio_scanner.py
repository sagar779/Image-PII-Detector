"""Tests for Method 3 AudioScanner."""

from pathlib import Path
from c2.handlers.audio_scanner import AudioScanner
from c2.detection.engine import DetectionEngine


def test_audio_scanner_wav(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = AudioScanner(settings, detection_engine)
    audio_path = corpus_root / "audio" / "spoken_pii_test.wav"
    result = scanner.scan(audio_path, "audio/spoken_pii_test.wav", "PDM-RES-030")

    assert result.capability_vector.AUDIO_TRANSCRIPTION == "FULLY_SCANNED"
    assert len(result.findings) >= 2
    cats = {f.category for f in result.findings}
    assert "CONTACT_DETAILS" in cats
    assert "GOVERNMENT_OFFICIAL_IDENTIFIERS" in cats
    # Verify segment timestamp is preserved in location
    assert any("time_range" in f.location for f in result.findings)


def test_audio_scanner_mp3(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = AudioScanner(settings, detection_engine)
    audio_path = corpus_root / "audio" / "spoken_pii_test.mp3"
    result = scanner.scan(audio_path, "audio/spoken_pii_test.mp3", "PDM-RES-031")

    assert result.capability_vector.AUDIO_TRANSCRIPTION == "FULLY_SCANNED"
    assert len(result.findings) >= 2


def test_audio_scanner_silence_negative(settings: dict, detection_engine: DetectionEngine, corpus_root: Path):
    scanner = AudioScanner(settings, detection_engine)
    audio_path = corpus_root / "audio" / "silence_negative.wav"
    result = scanner.scan(audio_path, "audio/silence_negative.wav", "PDM-RES-032")

    # Silence must be explicitly flagged and not reported as clean full scan
    assert result.capability_vector.AUDIO_TRANSCRIPTION == "NO_USABLE_SPEECH"
    assert len(result.findings) == 0
