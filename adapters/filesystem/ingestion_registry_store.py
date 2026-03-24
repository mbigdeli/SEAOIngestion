"""
App-only ingestion log: duplicate detection, history, import status.

Stored on disk — NOT in the SQL Server database (only contract/legacy tables belong there).
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from infrastructure.config.paths import app_data_root, ensure_app_dirs

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
_FILE_NAME = "ingestion_registry.json"


def _path() -> Path:
    ensure_app_dirs()
    return app_data_root() / _FILE_NAME


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_store() -> dict[str, Any]:
    return {"next_id": 1, "records": []}


def _load_unlocked() -> dict[str, Any]:
    p = _path()
    if not p.is_file():
        return _empty_store()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        log.warning("Ingestion registry file unreadable, starting fresh: %s", e)
        return _empty_store()
    if not isinstance(data, dict) or "records" not in data:
        return _empty_store()
    if "next_id" not in data or not isinstance(data["next_id"], int):
        data["next_id"] = max((r.get("id", 0) for r in data.get("records", [])), default=0) + 1
    if not isinstance(data["records"], list):
        data["records"] = []
    return data


def _save_unlocked(data: dict[str, Any]) -> None:
    p = _path()
    tmp = p.with_suffix(p.suffix + ".tmp")
    text = json.dumps(data, indent=2, ensure_ascii=False)
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


@dataclass
class RegistryRowSummary:
    file_sha256: str
    file_name: str
    status: str


def find_completed_by_hash(sha256: str) -> list[RegistryRowSummary]:
    with _LOCK:
        data = _load_unlocked()
        out: list[RegistryRowSummary] = []
        for r in data["records"]:
            if r.get("status") == "imported" and r.get("file_sha256") == sha256:
                out.append(
                    RegistryRowSummary(
                        str(r.get("file_sha256", "")),
                        str(r.get("file_name", "")),
                        str(r.get("status", "")),
                    )
                )
        return out


def find_by_name(file_name: str) -> list[RegistryRowSummary]:
    with _LOCK:
        data = _load_unlocked()
        matches = [r for r in data["records"] if r.get("file_name") == file_name]
        matches.sort(key=lambda r: int(r.get("id", 0)), reverse=True)
        return [
            RegistryRowSummary(
                str(r.get("file_sha256", "")),
                str(r.get("file_name", "")),
                str(r.get("status", "")),
            )
            for r in matches
        ]


def count_imported_with_filename_dates(start: str, end: str) -> int:
    with _LOCK:
        data = _load_unlocked()
        n = 0
        for r in data["records"]:
            if r.get("status") != "imported":
                continue
            if r.get("filename_start_date") == start and r.get("filename_end_date") == end:
                n += 1
        return n


def insert_registry_attempt(
    *,
    file_name: str,
    file_path: str,
    file_sha256: str,
    filename_start_date: str | None,
    filename_end_date: str | None,
    release_count: int | None,
    eligible_release_count: int | None,
    sample_ocids: str | None,
    duplicate_state: str | None,
    duplicate_reason: str | None,
    validation_note: str | None,
    status: str,
) -> int:
    now = _utc_now_iso()
    rec: dict[str, Any] = {
        "id": 0,
        "file_name": file_name,
        "file_path": file_path,
        "file_sha256": file_sha256,
        "filename_start_date": filename_start_date,
        "filename_end_date": filename_end_date,
        "release_count": release_count,
        "eligible_release_count": eligible_release_count,
        "sample_ocids": sample_ocids,
        "duplicate_state": duplicate_state,
        "duplicate_reason": duplicate_reason,
        "validation_note": validation_note,
        "status": status,
        "created_at": now,
        "updated_at": now,
        "import_completed_at": None,
        "error_message": None,
        "imported_releases": None,
        "skipped_ineligible": None,
    }
    with _LOCK:
        data = _load_unlocked()
        rid = int(data["next_id"])
        data["next_id"] = rid + 1
        rec["id"] = rid
        data["records"].append(rec)
        _save_unlocked(data)
    return rid


def update_registry_row(
    row_id: int,
    *,
    status: str | None = None,
    error_message: str | None = None,
    import_completed_at: bool = False,
    imported_releases: int | None = None,
    skipped_ineligible: int | None = None,
) -> None:
    now = _utc_now_iso()
    with _LOCK:
        data = _load_unlocked()
        found = False
        for r in data["records"]:
            if int(r.get("id", -1)) != row_id:
                continue
            found = True
            r["updated_at"] = now
            if status is not None:
                r["status"] = status
            if error_message is not None:
                r["error_message"] = error_message
            if import_completed_at:
                r["import_completed_at"] = now
            if imported_releases is not None:
                r["imported_releases"] = imported_releases
            if skipped_ineligible is not None:
                r["skipped_ineligible"] = skipped_ineligible
            break
        if found:
            _save_unlocked(data)


def fetch_imported_files_summary(limit: int = 500) -> list[dict[str, Any]]:
    with _LOCK:
        data = _load_unlocked()
        imported = [r for r in data["records"] if r.get("status") == "imported"]
        by_name: dict[str, list[dict[str, Any]]] = {}
        for r in imported:
            fn = str(r.get("file_name") or "")
            by_name.setdefault(fn, []).append(r)
        rows: list[dict[str, Any]] = []
        for fn, lst in by_name.items():
            if not fn:
                continue
            last = max(lst, key=lambda x: str(x.get("import_completed_at") or x.get("created_at") or ""))
            rels = [x.get("imported_releases") for x in lst if x.get("imported_releases") is not None]
            max_rel = max(rels) if rels else None
            rows.append(
                {
                    "file_name": fn,
                    "last_import_at": last.get("import_completed_at"),
                    "imported_releases": max_rel,
                    "file_sha256": last.get("file_sha256"),
                }
            )
        rows.sort(key=lambda x: str(x.get("last_import_at") or ""), reverse=True)
        return rows[:limit]


def fetch_recent_history(limit: int = 200) -> list[dict[str, Any]]:
    with _LOCK:
        data = _load_unlocked()
        recs = sorted(data["records"], key=lambda r: int(r.get("id", 0)), reverse=True)[:limit]
        return [
            {
                "id": r.get("id"),
                "file_name": r.get("file_name"),
                "file_path": r.get("file_path"),
                "file_sha256": r.get("file_sha256"),
                "status": r.get("status"),
                "duplicate_state": r.get("duplicate_state"),
                "created_at": r.get("created_at"),
                "import_completed_at": r.get("import_completed_at"),
                "validation_note": r.get("validation_note"),
                "error_message": r.get("error_message"),
            }
            for r in recs
        ]
