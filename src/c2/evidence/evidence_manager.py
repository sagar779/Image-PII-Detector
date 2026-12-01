"""Evidence Manager for C2.
Generates sanitized positive and negative evidence records conforming to c2.evidence/1.0.
Never persists sample fragments, masked tokens, or value digests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class EvidenceRecord:
    evidence_ref: str
    job_id: str
    resource_id: str
    category: str
    subtype: str
    detection_methods: list[str]
    rule_ids: list[str]
    ruleset_version: str
    inspection_status: str
    sample_count: int
    match_count: int
    total_estimate: int
    sanitized_summary: str
    location_chain: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "c2.evidence/1.0",
            "evidence_ref": self.evidence_ref,
            "job_id": self.job_id,
            "resource_id": self.resource_id,
            "category": self.category,
            "subtype": self.subtype,
            "detection_methods": self.detection_methods,
            "rule_ids": self.rule_ids,
            "ruleset_version": self.ruleset_version,
            "inspection_status": self.inspection_status,
            "sample_count": self.sample_count,
            "match_count": self.match_count,
            "total_estimate": self.total_estimate,
            "sanitized_summary": self.sanitized_summary,
            "location_chain": self.location_chain,
            "timestamp": self.timestamp,
        }
