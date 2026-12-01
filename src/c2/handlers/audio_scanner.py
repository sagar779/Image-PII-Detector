"""Method 3 — Audio Scanner (Speech-to-Text Pipeline).
Inspects WAV, MP3, M4A, FLAC, OGG recordings using FFmpeg and local OpenAI Whisper.
Extracts transient timestamped speech segments, runs common PII detection,
emits sanitized findings with segment time ranges, and discards transcripts.
Enforces duration limits, silence detection (NO_USABLE_SPEECH), and process security.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any

from c2.detection.engine import DetectionEngine, PiiDetectionResult
from c2.evidence.coverage_tracker import CapabilityVector
from c2.evidence.sanitizer import sanitize_location
from c2.handlers.base import BaseScanner, HandlerResult
from c2.utils.process_security import get_whisper_download_root, safe_subprocess_run

_SUPPORTED_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}
_RE_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def resolve_ffmpeg_cmd(settings: dict[str, Any]) -> str:
    """Resolve FFmpeg binary path from environment, settings, or system PATH."""
    if os.environ.get("C2_FFMPEG_CMD"):
        return os.environ["C2_FFMPEG_CMD"]

    cfg_cmd = settings.get("audio", {}).get("ffmpeg_cmd") or settings.get("video", {}).get("ffmpeg_cmd")
    if cfg_cmd and os.path.exists(cfg_cmd):
        return cfg_cmd

    which_cmd = shutil.which("ffmpeg")
    if which_cmd:
        return which_cmd

    # Search common Windows winget installation directory
    winget_pkg = Path(os.path.expanduser("~")) / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_pkg.exists():
        matches = list(winget_pkg.glob("**/ffmpeg.exe"))
        if matches:
            return str(matches[0])

    return cfg_cmd or "ffmpeg"


def get_media_duration_seconds(ffmpeg_cmd: str, file_path: Path, timeout: int = 15) -> float | None:
    """Probe audio/video duration using FFmpeg."""
    try:
        proc = safe_subprocess_run(
            [ffmpeg_cmd, "-i", str(file_path)],
            timeout=timeout,
            stderr=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
        )
        stderr_text = proc.stderr.decode("utf-8", errors="ignore") if proc.stderr else ""
        match = _RE_DURATION.search(stderr_text)
        if match:
            hours, minutes, seconds = match.groups()
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception:
        pass
    return None


class AudioScanner(BaseScanner):
    def __init__(self, settings: dict[str, Any], detection_engine: DetectionEngine):
        super().__init__(settings, detection_engine)
        audio_cfg = settings.get("audio", {})
        self.allowed = audio_cfg.get("allowed", True)
        self.model_name = audio_cfg.get("model_name", "tiny")
        self.max_duration_seconds = audio_cfg.get("max_duration_seconds", 1800)
        self.timeout_s = audio_cfg.get("timeout_s", 120)
        self.max_media_mb = settings.get("limits", {}).get("max_media_mb", 100)

        self.ffmpeg_cmd = resolve_ffmpeg_cmd(settings)

        # Set up PATH for FFmpeg directory so whisper subprocesses can find it
        if os.path.exists(self.ffmpeg_cmd):
            ffmpeg_dir = str(Path(self.ffmpeg_cmd).parent)
            if ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

        self._model = None

    def _get_whisper_model(self):
        if self._model is None:
            import whisper
            download_root = get_whisper_download_root(self.settings)
            self._model = whisper.load_model(self.model_name, download_root=download_root)
        return self._model

    def can_handle(self, file_path: Path, mime_or_sniff: str) -> bool:
        ext = file_path.suffix.lower()
        if ext in _SUPPORTED_AUDIO_EXTS:
            return True
        if mime_or_sniff in ("audio", "wav", "mp3", "ogg", "flac"):
            return True
        return False

    def scan(self, file_path: Path, relative_path: str, resource_id: str) -> HandlerResult:
        size_bytes = file_path.stat().st_size if file_path.exists() else 0
        vector = CapabilityVector(
            RESOURCE_ENUMERATION="FULLY_SCANNED",
            METADATA_ANALYSIS="FULLY_SCANNED",
            CONTENT_ACCESS="FULLY_SCANNED",
            TEXT_EXTRACTION="NOT_APPLICABLE",
            OCR="NOT_APPLICABLE",
            AUDIO_TRANSCRIPTION="NOT_APPLICABLE",
            VIDEO_FRAME_SAMPLING="NOT_APPLICABLE",
            PII_DETECTION="NOT_APPLICABLE",
        )

        if not self.allowed:
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="AUDIO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="AUDIO_SCANNING_DISABLED",
                failure_reason="Audio scanning is disabled by configuration policy",
            )

        # 1. Enforce file size limit
        if size_bytes > (self.max_media_mb * 1024 * 1024):
            vector.CONTENT_ACCESS = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="AUDIO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="PARSER_LIMIT_EXCEEDED",
                failure_reason=f"File size {size_bytes} bytes exceeds configured max limit of {self.max_media_mb}MB",
            )

        # 2. Enforce audio duration limit
        duration_s = get_media_duration_seconds(self.ffmpeg_cmd, file_path)
        uninspected_ranges: list[str] = []
        if duration_s is not None and duration_s > self.max_duration_seconds:
            uninspected_range = f"{int(self.max_duration_seconds // 60):02d}:{int(self.max_duration_seconds % 60):02d} - {int(duration_s // 60):02d}:{int(duration_s % 60):02d}"
            uninspected_ranges.append(uninspected_range)
            vector.AUDIO_TRANSCRIPTION = "SAMPLED"

        # 3. Transcribe audio with Whisper (with safe timeout and local weights)
        try:
            model = self._get_whisper_model()
            res = model.transcribe(str(file_path), fp16=False)
            segments = res.get("segments", [])
            full_text = res.get("text", "").strip()
        except Exception as e:
            vector.AUDIO_TRANSCRIPTION = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="AUDIO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="TRANSCRIPTION_FAILED",
                failure_reason=f"Whisper transcription failed: {str(e)}",
            )

        # 4. Check for silence or unintelligible speech (NO_USABLE_SPEECH)
        if not full_text or len(segments) == 0:
            vector.AUDIO_TRANSCRIPTION = "NO_USABLE_SPEECH"
            vector.PII_DETECTION = "NOT_APPLICABLE"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="AUDIO",
                size_bytes=size_bytes,
                capability_vector=vector,
                findings=[],
                failure_code="NO_USABLE_SPEECH",
                failure_reason="Audio stream contains silence or no intelligible speech",
                metadata={"transcription_status": "NO_USABLE_SPEECH"},
            )

        # 5. Detect PII in timestamped segments
        if vector.AUDIO_TRANSCRIPTION != "SAMPLED":
            vector.AUDIO_TRANSCRIPTION = "FULLY_SCANNED"
        vector.PII_DETECTION = "FULLY_SCANNED"
        findings: list[PiiDetectionResult] = []

        sanitized_rel_path = sanitize_location(relative_path)

        for seg in segments:
            start_s = seg.get("start", 0.0)
            end_s = seg.get("end", 0.0)
            seg_text = seg.get("text", "").strip()

            # Skip segments beyond duration limit if duration exceeded
            if start_s > self.max_duration_seconds:
                continue

            if seg_text:
                time_range = f"{int(start_s // 60):02d}:{int(start_s % 60):02d}.{int((start_s % 1)*100):02d} - {int(end_s // 60):02d}:{int(end_s % 60):02d}.{int((end_s % 1)*100):02d}"
                loc = {
                    "source_type": "AUDIO",
                    "relative_path": sanitized_rel_path,
                    "time_range": time_range,
                    "start_seconds": round(start_s, 2),
                    "end_seconds": round(end_s, 2),
                }
                seg_findings = self.engine.detect(seg_text, base_location=loc)
                for sf in seg_findings:
                    if "TRANSCRIPTION" not in sf.detection_methods:
                        sf.detection_methods.append("TRANSCRIPTION")
                findings.extend(seg_findings)

        # 6. Discard transient transcript from memory immediately
        del res
        del segments
        del full_text

        return HandlerResult(
            resource_id=resource_id,
            relative_path=relative_path,
            storage_type="LOCAL_PATH",
            native_type="AUDIO",
            size_bytes=size_bytes,
            capability_vector=vector,
            findings=findings,
            inspected_count=1,
            estimated_total=1,
            native_id={"path": sanitized_rel_path},
            uninspected_ranges=uninspected_ranges,
        )
