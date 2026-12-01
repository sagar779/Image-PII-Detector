"""Scope and Asset Manager for C2.
Enforces that every scanned directory and file resides strictly inside approved targets.
Normalizes paths and assigns stable resource IDs (PDM-RES-xxxxxx).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class ScopeManager:
    def __init__(self, approved_targets: list[dict[str, Any]]):
        self.approved_targets = approved_targets
        self._counter = 0

    def next_resource_id(self) -> str:
        self._counter += 1
        return f"PDM-RES-{self._counter:06d}"

    def is_in_scope(self, path: Path | str) -> tuple[bool, dict[str, Any] | None]:
        resolved = Path(path).resolve()
        for target in self.approved_targets:
            target_path_str = target.get("path")
            if target_path_str:
                target_resolved = Path(target_path_str).resolve()
                try:
                    resolved.relative_to(target_resolved)
                    return True, target
                except ValueError:
                    pass
        return False, None
