"""User-writable application data paths (Windows-first)."""

from __future__ import annotations

import os
from pathlib import Path


def app_data_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "SEAOIngestion"
    return Path.home() / ".seao_ingestion"


def ensure_app_dirs() -> None:
    root = app_data_root()
    (root / "profiles").mkdir(parents=True, exist_ok=True)
    (root / "logs").mkdir(parents=True, exist_ok=True)


def app_log_file() -> Path:
    ensure_app_dirs()
    return app_data_root() / "logs" / "seao_ingestion.log"


def profiles_dir() -> Path:
    ensure_app_dirs()
    return app_data_root() / "profiles"


def session_prefs_path() -> Path:
    """Last-used profile id and similar lightweight UI prefs (no secrets)."""
    ensure_app_dirs()
    return app_data_root() / "session.json"
