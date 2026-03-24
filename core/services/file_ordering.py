"""Filename date extraction and sort key (legacy main.py semantics)."""

from __future__ import annotations

import re
from pathlib import Path

_FILENAME_DATE_RE = re.compile(r"_(\d{8})_(\d{8})\.json$", re.IGNORECASE)


def extract_date_from_filename(filename: str) -> tuple[str | None, str | None]:
    m = _FILENAME_DATE_RE.search(filename)
    if m:
        return m.group(1), m.group(2)
    return None, None


def sort_key_for_path(path: Path) -> tuple[str, str, str]:
    start, end = extract_date_from_filename(path.name)
    return (start or "", end or "", path.name.lower())


def sorted_json_paths(paths: list[Path]) -> list[Path]:
    return sorted(paths, key=sort_key_for_path)
