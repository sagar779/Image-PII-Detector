"""File Discovery and Dispatcher for C2.
Recursively enumerates files, enforces allowed_extensions policy,
detects actual formats via metadata and content signatures,
routes eligible files to handlers, and tracks unsupported or uninspected files.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from c2.detection.engine import DetectionEngine
from c2.evidence.coverage_tracker import CapabilityVector
from c2.evidence.sanitizer import sanitize_location
from c2.handlers.audio_scanner import AudioScanner
from c2.handlers.base import BaseScanner, HandlerResult
from c2.handlers.document_scanner import DocumentScanner
from c2.handlers.image_scanner import ImageScanner
from c2.handlers.video_scanner import VideoScanner
from c2.scope.manager import ScopeManager

_MAGIC_MAP = [
    (b"%PDF", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"PK\x03\x04", "zip_ooxml"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole_cfbf"),
    (b"RIFF", "riff_media"),
    (b"ID3", "mp3"),
]


def sniff_magic(file_path: Path) -> str:
    """Detect format from initial magic bytes."""
    try:
        with open(file_path, "rb") as f:
            header = f.read(32)
        if not header:
            return "empty"
        for magic, kind in _MAGIC_MAP:
            if header.startswith(magic):
                return kind
        # Check for MP4 / QuickTime ftyp
        if len(header) >= 12 and header[4:8] == b"ftyp":
            return "mp4"
        # Check for plain ASCII / UTF-8 text
        try:
            header.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            pass
        return "binary"
    except Exception:
        return "unreadable"


class FileDispatcher:
    def __init__(self, settings: dict[str, Any], scope_manager: ScopeManager, detection_engine: DetectionEngine):
        self.settings = settings
        self.scope = scope_manager
        self.engine = detection_engine

        # Instantiate handlers
        self.image_scanner = ImageScanner(settings, detection_engine)
        self.doc_scanner = DocumentScanner(settings, detection_engine)
        self.audio_scanner = AudioScanner(settings, detection_engine)
        self.video_scanner = VideoScanner(settings, detection_engine)

        self.handlers: list[BaseScanner] = [
            self.image_scanner,
            self.doc_scanner,
            self.audio_scanner,
            self.video_scanner,
        ]

        limits = settings.get("limits", {})
        self.allowed_extensions = set(f".{ext.lower().lstrip('.')}" for ext in limits.get("allowed_extensions", []))
        self.max_depth = limits.get("max_enumeration_depth", 20)
        self.max_resources = limits.get("max_resources_per_target", 200_000)

    def discover_files(self, scan_root: Path) -> list[tuple[Path, str]]:
        """Recursively enumerate files under scan_root within depth limits."""
        discovered: list[tuple[Path, str]] = []
        root_resolved = scan_root.resolve()
        if root_resolved.is_file():
            return [(root_resolved, root_resolved.name)]

        for dirpath, dirnames, filenames in os.walk(root_resolved):
            curr_depth = len(Path(dirpath).relative_to(root_resolved).parts)
            if curr_depth > self.max_depth:
                dirnames.clear()
                continue

            for fname in sorted(filenames):
                # Skip hidden/system files and corpus control files
                if fname.startswith(".") or fname.startswith("~$") or fname in ("corpus_manifest.json", "expected_results.csv", "README.md"):
                    continue

                full_path = Path(dirpath) / fname
                rel_path = full_path.relative_to(root_resolved).as_posix()
                discovered.append((full_path, rel_path))
                if len(discovered) >= self.max_resources:
                    break

            if len(discovered) >= self.max_resources:
                break

        return discovered

    def dispatch(self, file_path: Path, relative_path: str, resource_id: str) -> HandlerResult:
        """Route file to appropriate handler or mark unsupported according to policy."""
        sanitized_rel_path = sanitize_location(relative_path)

        # 1. Scope check
        in_scope, target = self.scope.is_in_scope(file_path)
        if not in_scope:
            vector = CapabilityVector(RESOURCE_ENUMERATION="SKIPPED", CONTENT_ACCESS="SKIPPED")
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="OUT_OF_SCOPE",
                size_bytes=0,
                capability_vector=vector,
                failure_code="OUT_OF_SCOPE_BLOCKED",
                failure_reason=f"Path {sanitized_rel_path} is outside approved targets",
                native_id={"path": sanitized_rel_path},
            )

        size_bytes = file_path.stat().st_size if file_path.exists() else 0
        ext = file_path.suffix.lower()

        # 2. Allowed Extensions Policy Check
        if self.allowed_extensions and ext not in self.allowed_extensions:
            vector = CapabilityVector(
                RESOURCE_ENUMERATION="FULLY_SCANNED",
                METADATA_ANALYSIS="FULLY_SCANNED",
                CONTENT_ACCESS="NOT_APPLICABLE",
                TEXT_EXTRACTION="UNSUPPORTED",
                OCR="NOT_APPLICABLE",
                AUDIO_TRANSCRIPTION="NOT_APPLICABLE",
                VIDEO_FRAME_SAMPLING="NOT_APPLICABLE",
                PII_DETECTION="NOT_APPLICABLE",
            )
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="UNSUPPORTED",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="UNSUPPORTED_FORMAT",
                failure_reason=f"File extension '{ext}' is not permitted by allowed_extensions policy",
                native_id={"path": sanitized_rel_path},
            )

        sniffed = sniff_magic(file_path)

        # 3. Check each handler
        for handler in self.handlers:
            if handler.can_handle(file_path, sniffed):
                try:
                    return handler.scan(file_path, relative_path, resource_id)
                except Exception as e:
                    vector = CapabilityVector(CONTENT_ACCESS="FAILED", TEXT_EXTRACTION="FAILED")
                    return HandlerResult(
                        resource_id=resource_id,
                        relative_path=relative_path,
                        storage_type="LOCAL_PATH",
                        native_type="ERROR",
                        size_bytes=size_bytes,
                        capability_vector=vector,
                        failure_code="PARSER_FAILED",
                        failure_reason=f"Handler {handler.__class__.__name__} failed: {type(e).__name__}",
                        native_id={"path": sanitized_rel_path},
                    )

        # 4. If no handler can handle the file: mark UNSUPPORTED explicitly
        vector = CapabilityVector(
            RESOURCE_ENUMERATION="FULLY_SCANNED",
            METADATA_ANALYSIS="FULLY_SCANNED",
            CONTENT_ACCESS="NOT_APPLICABLE",
            TEXT_EXTRACTION="UNSUPPORTED",
            OCR="NOT_APPLICABLE",
            AUDIO_TRANSCRIPTION="NOT_APPLICABLE",
            VIDEO_FRAME_SAMPLING="NOT_APPLICABLE",
            PII_DETECTION="NOT_APPLICABLE",
        )
        return HandlerResult(
            resource_id=resource_id,
            relative_path=relative_path,
            storage_type="LOCAL_PATH",
            native_type="UNSUPPORTED",
            size_bytes=size_bytes,
            capability_vector=vector,
            failure_code="UNSUPPORTED_FORMAT",
            failure_reason=f"No compatible parser for file: {sanitized_rel_path} (sniffed: {sniffed})",
            native_id={"path": sanitized_rel_path},
        )
