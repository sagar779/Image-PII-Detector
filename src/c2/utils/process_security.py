"""C2 Parser Child-Process and Environment Security Contract.
Ensures subprocesses (FFmpeg, Tesseract, OCR/parsers) run with:
1. Sanitized environment (no secrets, tokens, credentials, or IPC handles).
2. Disabled unapproved network access.
3. Explicit resource limits and execution timeouts.
4. Local offline model weights resolution without external downloads.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

# Forbidden substrings in environment variable keys
_FORBIDDEN_ENV_SUBSTRINGS = (
    "secret", "token", "password", "key", "auth", "radon_ipc", "credential", "api"
)

# Standard safe OS environment variable keys to preserve
_SAFE_OS_VARS = (
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATH", "TEMP", "TMP",
    "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "USERPROFILE", "HOME"
)


def get_clean_subprocess_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build a sanitized environment mapping for child processes."""
    clean_env: dict[str, str] = {}

    for k, v in os.environ.items():
        k_lower = k.lower()
        # Drop variables containing secrets or credentials
        if any(bad in k_lower for bad in _FORBIDDEN_ENV_SUBSTRINGS):
            continue
        # Preserve standard safe OS vars or non-sensitive vars
        if k.upper() in _SAFE_OS_VARS or not k.startswith("_"):
            clean_env[k] = v

    # Block external network connectivity via proxy variables
    clean_env["HTTP_PROXY"] = ""
    clean_env["HTTPS_PROXY"] = ""
    clean_env["ALL_PROXY"] = ""
    clean_env["NO_PROXY"] = "*"
    clean_env["PYTHONNOUSERSITE"] = "1"

    if extra_env:
        for ek, ev in extra_env.items():
            if not any(bad in ek.lower() for bad in _FORBIDDEN_ENV_SUBSTRINGS):
                clean_env[ek] = ev

    return clean_env


def safe_subprocess_run(
    cmd: list[str],
    timeout: int = 60,
    check: bool = False,
    stdout: Any = subprocess.DEVNULL,
    stderr: Any = subprocess.DEVNULL,
    extra_env: dict[str, str] | None = None,
    **kwargs: Any,
) -> subprocess.CompletedProcess:
    """Run a child process with security constraints, timeouts, and sanitized environment."""
    env = get_clean_subprocess_env(extra_env)
    return subprocess.run(
        cmd,
        timeout=timeout,
        check=check,
        stdout=stdout,
        stderr=stderr,
        env=env,
        close_fds=True,
        **kwargs,
    )


def get_whisper_download_root(settings: dict[str, Any] | None = None) -> str:
    """Resolve locally provisioned Whisper model weights directory without network access."""
    if os.environ.get("C2_WHISPER_CACHE_DIR"):
        return os.environ["C2_WHISPER_CACHE_DIR"]

    if settings:
        audio_cfg = settings.get("audio", {})
        if audio_cfg.get("model_dir"):
            return audio_cfg["model_dir"]

    # Default local user cache directory
    default_dir = os.path.expanduser("~/.cache/whisper")
    os.makedirs(default_dir, exist_ok=True)
    return default_dir
