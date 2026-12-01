"""Method 4 — Video Scanner (Dual Frame OCR + Audio Transcription Pipeline).
Inspects MP4 and other video formats.
Extracts sampled frames at configurable intervals, performs OCR on frames,
extracts audio track, transcribes spoken speech with Whisper,
maps findings with separate visual and audio timestamps, and cleans up all temporary files.
Enforces frame caps, duration limits, uninspected range recording, and process security.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import pytesseract
from PIL import Image

from c2.detection.engine import DetectionEngine, PiiDetectionResult
from c2.evidence.coverage_tracker import CapabilityVector
from c2.evidence.sanitizer import sanitize_location
from c2.handlers.audio_scanner import get_media_duration_seconds, resolve_ffmpeg_cmd
from c2.handlers.base import BaseScanner, HandlerResult
from c2.utils.process_security import get_whisper_download_root, safe_subprocess_run

_SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}


class VideoScanner(BaseScanner):
    def __init__(self, settings: dict[str, Any], detection_engine: DetectionEngine):
        super().__init__(settings, detection_engine)
        video_cfg = settings.get("video", {})
        self.allowed = video_cfg.get("allowed", True)
        self.sample_fps = float(video_cfg.get("sample_fps", 1.0))
        self.max_sampled_frames = int(video_cfg.get("max_sampled_frames", 120))
        self.timeout_s = int(video_cfg.get("timeout_s", 180))
        self.max_media_mb = settings.get("limits", {}).get("max_media_mb", 100)

        self.ffmpeg_cmd = resolve_ffmpeg_cmd(settings)

        ocr_cfg = settings.get("ocr", {})
        self.tesseract_cmd = os.environ.get("C2_TESSERACT_CMD") or ocr_cfg.get("tesseract_cmd", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        self.ocr_languages = "+".join(ocr_cfg.get("languages", ["eng"]))

        audio_cfg = settings.get("audio", {})
        self.audio_model_name = audio_cfg.get("model_name", "tiny")

        # Set up PATH for FFmpeg
        if os.path.exists(self.ffmpeg_cmd):
            ffmpeg_dir = str(Path(self.ffmpeg_cmd).parent)
            if ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

        self._whisper_model = None

    def _get_whisper_model(self):
        if self._whisper_model is None:
            import whisper
            download_root = get_whisper_download_root(self.settings)
            self._whisper_model = whisper.load_model(self.audio_model_name, download_root=download_root)
        return self._whisper_model

    def can_handle(self, file_path: Path, mime_or_sniff: str) -> bool:
        ext = file_path.suffix.lower()
        if ext in _SUPPORTED_VIDEO_EXTS:
            return True
        if mime_or_sniff in ("video", "mp4", "mkv", "avi", "webm"):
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
            VIDEO_FRAME_SAMPLING="SAMPLED",
            PII_DETECTION="NOT_APPLICABLE",
        )

        if not self.allowed:
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="VIDEO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="VIDEO_SCANNING_DISABLED",
                failure_reason="Video scanning is disabled by configuration policy",
            )

        # 1. Enforce file size limit
        if size_bytes > (self.max_media_mb * 1024 * 1024):
            vector.CONTENT_ACCESS = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="VIDEO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="PARSER_LIMIT_EXCEEDED",
                failure_reason=f"File size {size_bytes} exceeds limit of {self.max_media_mb}MB",
            )

        # 2. Probe video duration to detect uninspected ranges beyond frame cap
        duration_s = get_media_duration_seconds(self.ffmpeg_cmd, file_path)
        uninspected_ranges: list[str] = []
        is_capped = False

        if duration_s is not None:
            max_inspectable_seconds = self.max_sampled_frames / self.sample_fps
            if duration_s > max_inspectable_seconds:
                is_capped = True
                uninspected_range = (
                    f"{int(max_inspectable_seconds // 60):02d}:{int(max_inspectable_seconds % 60):02d} - "
                    f"{int(duration_s // 60):02d}:{int(duration_s % 60):02d}"
                )
                uninspected_ranges.append(uninspected_range)

        temp_dir = tempfile.mkdtemp(prefix="c2_video_")
        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(relative_path)
        frame_files: list[Path] = []

        try:
            # 3. Visual Path: Extract frames at sample_fps up to max_sampled_frames
            frame_pattern = os.path.join(temp_dir, "frame_%04d.png")
            cmd_frames = [
                self.ffmpeg_cmd,
                "-y",
                "-i", str(file_path),
                "-vf", f"fps={self.sample_fps}",
                "-vframes", str(self.max_sampled_frames),
                frame_pattern,
            ]
            safe_subprocess_run(cmd_frames, timeout=self.timeout_s, check=True)

            frame_files = sorted(Path(temp_dir).glob("frame_*.png"))
            if frame_files:
                vector.OCR = "SAMPLED" if is_capped else "FULLY_SCANNED"
                vector.VIDEO_FRAME_SAMPLING = "SAMPLED"
                if os.path.exists(self.tesseract_cmd):
                    pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd

                for f_idx, frame_path in enumerate(frame_files, start=1):
                    timestamp_s = (f_idx - 1) / self.sample_fps
                    time_str = f"{int(timestamp_s // 60):02d}:{int(timestamp_s % 60):02d}.{int((timestamp_s % 1)*100):02d}"

                    with Image.open(frame_path) as img:
                        frame_text = pytesseract.image_to_string(img, lang=self.ocr_languages)

                    stripped = frame_text.strip()
                    if stripped:
                        loc = {
                            "source_type": "VIDEO_FRAME",
                            "relative_path": sanitized_rel_path,
                            "frame_number": f_idx,
                            "timestamp": time_str,
                            "timestamp_seconds": round(timestamp_s, 2),
                            "detection_path": "VISUAL_OCR",
                        }
                        frame_findings = self.engine.detect(stripped, base_location=loc)
                        for ff in frame_findings:
                            if "OCR" not in ff.detection_methods:
                                ff.detection_methods.append("OCR")
                        findings.extend(frame_findings)

            # 4. Audio Path: Extract audio track to temporary WAV
            audio_path = os.path.join(temp_dir, "extracted_audio.wav")
            cmd_audio = [
                self.ffmpeg_cmd,
                "-y",
                "-i", str(file_path),
                "-vn",
                "-acodec", "pcm_s16le",
                "-ar", "16000",
                audio_path,
            ]
            audio_proc = safe_subprocess_run(cmd_audio, timeout=self.timeout_s)

            if audio_proc.returncode == 0 and os.path.exists(audio_path) and os.path.getsize(audio_path) > 1000:
                vector.AUDIO_TRANSCRIPTION = "SAMPLED" if is_capped else "FULLY_SCANNED"
                try:
                    model = self._get_whisper_model()
                    audio_res = model.transcribe(audio_path, fp16=False)
                    segments = audio_res.get("segments", [])

                    for seg in segments:
                        start_s = seg.get("start", 0.0)
                        end_s = seg.get("end", 0.0)
                        seg_text = seg.get("text", "").strip()

                        if seg_text:
                            time_range = f"{int(start_s // 60):02d}:{int(start_s % 60):02d}.{int((start_s % 1)*100):02d} - {int(end_s // 60):02d}:{int(end_s % 60):02d}.{int((end_s % 1)*100):02d}"
                            loc = {
                                "source_type": "VIDEO_AUDIO",
                                "relative_path": sanitized_rel_path,
                                "time_range": time_range,
                                "start_seconds": round(start_s, 2),
                                "end_seconds": round(end_s, 2),
                                "detection_path": "AUDIO_TRANSCRIPTION",
                            }
                            speech_findings = self.engine.detect(seg_text, base_location=loc)
                            for sf in speech_findings:
                                if "TRANSCRIPTION" not in sf.detection_methods:
                                    sf.detection_methods.append("TRANSCRIPTION")
                            findings.extend(speech_findings)

                except Exception:
                    vector.AUDIO_TRANSCRIPTION = "FAILED"
            else:
                vector.AUDIO_TRANSCRIPTION = "NOT_APPLICABLE"

            vector.PII_DETECTION = "FULLY_SCANNED"

        except Exception as e:
            vector.CONTENT_ACCESS = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="VIDEO",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="VIDEO_PROCESSING_FAILED",
                failure_reason=f"Failed to process video: {str(e)}",
            )
        finally:
            # Ephemeral cleanup of all frames and audio files
            shutil.rmtree(temp_dir, ignore_errors=True)

        inspected_count = len(frame_files)
        estimated_total = max(int(duration_s * self.sample_fps), inspected_count) if duration_s else inspected_count

        failure_code = "SAMPLED_FRAME_CAP_REACHED" if is_capped else None
        failure_reason = f"Video exceeds max sampled frames ({self.max_sampled_frames}); range {uninspected_ranges[0]} was uninspected" if is_capped else None

        return HandlerResult(
            resource_id=resource_id,
            relative_path=relative_path,
            storage_type="LOCAL_PATH",
            native_type="VIDEO",
            size_bytes=size_bytes,
            capability_vector=vector,
            findings=findings,
            inspected_count=inspected_count,
            estimated_total=estimated_total,
            failure_code=failure_code,
            failure_reason=failure_reason,
            native_id={"path": sanitized_rel_path, "frames_sampled": inspected_count},
            uninspected_ranges=uninspected_ranges,
        )
