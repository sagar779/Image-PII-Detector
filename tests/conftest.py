"""Pytest fixtures for C2 test suite."""

from __future__ import annotations

import os
import sys
from pathlib import Path
import pytest
import yaml

# Ensure src is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from c2.detection.engine import DetectionEngine
from c2.scope.manager import ScopeManager


def resolve_test_corpus_root() -> Path:
    """Resolve test corpus root with priority: env var -> repository fixtures -> legacy path."""
    if os.environ.get("C2_CORPUS_ROOT"):
        p = Path(os.environ["C2_CORPUS_ROOT"]).resolve()
        if p.exists():
            return p

    repo_fixtures = PROJECT_ROOT / "tests" / "fixtures" / "corpus"
    if repo_fixtures.exists() and any(repo_fixtures.iterdir()):
        return repo_fixtures.resolve()

    legacy_downloads = Path(r"C:\Users\sagar\Downloads\C2_PII_Test_Corpus\C2_PII_Test_Corpus")
    if legacy_downloads.exists():
        return legacy_downloads.resolve()

    return repo_fixtures.resolve()


@pytest.fixture
def corpus_root() -> Path:
    return resolve_test_corpus_root()


@pytest.fixture
def settings() -> dict:
    settings_file = PROJECT_ROOT / "config" / "components" / "C2" / "settings.yaml"
    with open(settings_file, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    # Allow environment variable overrides for external tools
    if os.environ.get("C2_FFMPEG_CMD"):
        data.setdefault("audio", {})["ffmpeg_cmd"] = os.environ["C2_FFMPEG_CMD"]
        data.setdefault("video", {})["ffmpeg_cmd"] = os.environ["C2_FFMPEG_CMD"]
    if os.environ.get("C2_TESSERACT_CMD"):
        data.setdefault("ocr", {})["tesseract_cmd"] = os.environ["C2_TESSERACT_CMD"]

    return data


@pytest.fixture
def approved_targets(corpus_root) -> list[dict]:
    targets_file = PROJECT_ROOT / "config" / "components" / "C2" / "approved_targets.yaml"
    with open(targets_file, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
        targets = data.get("approved_targets", [])

    # Ensure the active corpus_root is recognized as an approved target
    has_corpus = any(
        Path(t.get("path", "")).resolve() == corpus_root.resolve()
        for t in targets
    )
    if not has_corpus:
        targets.append({
            "id": "active-test-corpus",
            "type": "path",
            "path": str(corpus_root.resolve()),
            "description": "Active test corpus fixture root",
        })

    return targets


@pytest.fixture
def detection_engine(settings) -> DetectionEngine:
    ruleset_ver = settings.get("detection", {}).get("ruleset_version", "c2-rules-2026.10")
    return DetectionEngine(ruleset_version=ruleset_ver, allow_test_corpus=True)


@pytest.fixture
def scope_manager(approved_targets) -> ScopeManager:
    return ScopeManager(approved_targets)
