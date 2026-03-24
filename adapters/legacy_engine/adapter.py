"""Wrap legacy create_tables + insert_json_data with structured results."""

from __future__ import annotations

import logging
import traceback
from dataclasses import dataclass, field
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyodbc

from adapters.legacy_engine.data_insertion import insert_json_data
from adapters.legacy_engine.table_creation import create_tables

log = logging.getLogger(__name__)


@dataclass
class ImportFileResult:
    success: bool
    file_path: str
    error_message: str | None = None
    traceback_text: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)


class LegacyIngestionEngine:
    """Preserves per-file commit/rollback when used with one connection per batch item."""

    def ensure_schema(self, cursor: pyodbc.Cursor) -> None:
        create_tables(cursor)

    def import_one_file(
        self,
        cursor: pyodbc.Cursor,
        file_path: Path | str,
        progress_callback: Callable[[str], None] | None = None,
    ) -> ImportFileResult:
        p = str(file_path)
        try:
            log.info("insert_json_data starting: %s", p)
            stats = insert_json_data(cursor, file_path=p, progress_callback=progress_callback)
            log.info("insert_json_data finished: %s", p)
            if stats is None:
                stats = {"imported": 0, "skipped_ineligible": 0, "skipped_no_ocid": 0}
            return ImportFileResult(True, p, stats=stats)
        except Exception as e:
            tb = traceback.format_exc()
            log.exception("Import failed for %s", p)
            return ImportFileResult(False, p, error_message=str(e), traceback_text=tb, stats={})
