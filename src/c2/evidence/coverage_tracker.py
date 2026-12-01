"""Coverage Tracker and Capability Vector Management for C2.
Tracks inspection completeness across distinct media and parsing capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# Ordered state hierarchy: weakest non-NA capability determines overall state.
# States higher in the list override / weaken states lower in the list.
_STATE_PRECEDENCE = [
    "FAILED",
    "PERMISSION_DENIED",
    "UNSUPPORTED",
    "OUT_OF_SCOPE_BLOCKED",
    "TIMED_OUT",
    "RATE_LIMITED",
    "SKIPPED",
    "METADATA_ONLY",
    "NO_USABLE_SPEECH",
    "OCR_NO_USABLE_TEXT",
    "PARTIALLY_SCANNED",
    "SAMPLED",
    "FULLY_SCANNED",
]

# Mapping from capability-specific edge states to canonical overall states
_OVERALL_STATE_MAP = {
    "NO_USABLE_SPEECH": "PARTIALLY_SCANNED",
    "OCR_NO_USABLE_TEXT": "PARTIALLY_SCANNED",
}


@dataclass
class CapabilityVector:
    RESOURCE_ENUMERATION: str = "FULLY_SCANNED"
    METADATA_ANALYSIS: str = "FULLY_SCANNED"
    CONTENT_ACCESS: str = "FULLY_SCANNED"
    TEXT_EXTRACTION: str = "NOT_APPLICABLE"
    OCR: str = "NOT_APPLICABLE"
    AUDIO_TRANSCRIPTION: str = "NOT_APPLICABLE"
    VIDEO_FRAME_SAMPLING: str = "NOT_APPLICABLE"
    PII_DETECTION: str = "NOT_APPLICABLE"

    def to_dict(self) -> dict[str, str]:
        return {
            "RESOURCE_ENUMERATION": self.RESOURCE_ENUMERATION,
            "METADATA_ANALYSIS": self.METADATA_ANALYSIS,
            "CONTENT_ACCESS": self.CONTENT_ACCESS,
            "TEXT_EXTRACTION": self.TEXT_EXTRACTION,
            "OCR": self.OCR,
            "AUDIO_TRANSCRIPTION": self.AUDIO_TRANSCRIPTION,
            "VIDEO_FRAME_SAMPLING": self.VIDEO_FRAME_SAMPLING,
            "PII_DETECTION": self.PII_DETECTION,
        }

    def compute_overall_state(self) -> str:
        applicable_states = [
            v for v in self.to_dict().values()
            if v != "NOT_APPLICABLE"
        ]
        if not applicable_states:
            return "METADATA_ONLY"
        # Unknown edge states (OCR_FAILED, OCR_LIMIT_EXCEEDED, ...) mean the content was not read:
        # never let them fall through to FULLY_SCANNED, which would report the file as clean.
        if any(s not in _STATE_PRECEDENCE for s in applicable_states):
            return "FAILED"

        # Return the weakest state according to precedence hierarchy
        for state in _STATE_PRECEDENCE:
            if state in applicable_states:
                # Map domain-specific states (e.g. NO_USABLE_SPEECH) to canonical overall states
                return _OVERALL_STATE_MAP.get(state, state)
        return "FULLY_SCANNED"


@dataclass
class CoverageRecord:
    coverage_ref: str
    resource_id: str
    state: str
    vector: dict[str, str]
    inspected_count: int
    estimated_total: int
    reason: str | None = None
    sanitized_reason: str | None = None
    uninspected_ranges: list[str] = field(default_factory=list)
    exclusions: list[dict[str, Any]] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "schema": "c2.coverage/1.0",
            "coverage_ref": self.coverage_ref,
            "resource_id": self.resource_id,
            "state": self.state,
            "vector": self.vector,
            "inspected_count": self.inspected_count,
            "estimated_total": self.estimated_total,
            "timestamp": self.timestamp,
        }
        if self.reason:
            d["reason"] = self.reason
        if self.sanitized_reason:
            d["sanitized_reason"] = self.sanitized_reason
        if self.uninspected_ranges:
            d["uninspected_ranges"] = self.uninspected_ranges
        if self.exclusions:
            d["exclusions"] = self.exclusions
        return d
