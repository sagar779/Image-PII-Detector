"""Abstract Base Extraction Handler for C2."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from c2.detection.engine import DetectionEngine, PiiDetectionResult
from c2.evidence.coverage_tracker import CapabilityVector


@dataclass
class HandlerResult:
    resource_id: str
    relative_path: str
    storage_type: str
    native_type: str
    size_bytes: int
    capability_vector: CapabilityVector
    findings: list[PiiDetectionResult] = field(default_factory=list)
    inspected_count: int = 1
    estimated_total: int = 1
    failure_code: str | None = None
    failure_reason: str | None = None
    native_id: dict[str, Any] = field(default_factory=dict)
    reconnect_basis: str = "LOCATION"
    metadata: dict[str, Any] = field(default_factory=dict)
    uninspected_ranges: list[str] = field(default_factory=list)
    exclusions: list[dict[str, Any]] = field(default_factory=list)  # sanitized {subtype, zone, reason, count}


class BaseScanner(ABC):
    def __init__(self, settings: dict[str, Any], detection_engine: DetectionEngine):
        self.settings = settings
        self.engine = detection_engine

    @abstractmethod
    def can_handle(self, file_path: Path, mime_or_sniff: str) -> bool:
        """Check if this scanner can handle the given file."""
        pass

    @abstractmethod
    def scan(self, file_path: Path, relative_path: str, resource_id: str) -> HandlerResult:
        """Scan file and return findings and coverage."""
        pass
