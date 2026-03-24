"""Background validation and import (keeps UI responsive)."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from adapters.database.connection import connect
from adapters.filesystem.files import sha256_file
from adapters.filesystem import ingestion_registry_store as ing_store
from adapters.legacy_engine.adapter import LegacyIngestionEngine
from core.models.queue_item import DuplicateState, FileQueueItem
from core.services.duplicate_detection import assess_duplicates
from core.services.file_ordering import extract_date_from_filename, sorted_json_paths
from core.services.json_validation import validate_seao_json_file
from infrastructure.config.profiles import ConnectionProfile

log = logging.getLogger(__name__)


class ValidateWorker(QThread):
    log_line = Signal(str)
    """current = files fully done so far, total = file count, detail = message or current file name."""
    progress = Signal(int, int, str)
    finished_ok = Signal()

    def __init__(self, items: list[FileQueueItem], profile: ConnectionProfile, password: str) -> None:
        super().__init__()
        self.items = items
        self.profile = profile
        self.password = password

    def run(self) -> None:
        conn = connect(self.profile, self.password)
        try:
            cur = conn.cursor()
            engine = LegacyIngestionEngine()
            engine.ensure_schema(cur)
            conn.commit()

            n = len(self.items)
            self.progress.emit(0, max(n, 1), "Starting validation…")
            for i, item in enumerate(self.items):
                self.progress.emit(i, n, item.name)
                self.log_line.emit(f"Validating ({i + 1}/{n}): {item.name}")
                item.sha256 = sha256_file(item.path)
                start, end = extract_date_from_filename(item.name)
                item.filename_start, item.filename_end = start, end
                item.validation = validate_seao_json_file(item.path)
                sample_str = ",".join(item.validation.sample_ocids) if item.validation else ""

                if not item.validation.ok:
                    rid = ing_store.insert_registry_attempt(
                        file_name=item.name,
                        file_path=str(item.path),
                        file_sha256=item.sha256,
                        filename_start_date=start,
                        filename_end_date=end,
                        release_count=item.validation.release_count if item.validation else None,
                        eligible_release_count=item.validation.eligible_count if item.validation else None,
                        sample_ocids=sample_str or None,
                        duplicate_state=None,
                        duplicate_reason=None,
                        validation_note=item.validation.message if item.validation else "",
                        status="validation_failed",
                    )
                    item.registry_row_id = rid
                    item.duplicate = None
                    self.progress.emit(i + 1, n, item.name)
                    continue

                dup = assess_duplicates(
                    cur,
                    file_name=item.name,
                    file_sha256=item.sha256,
                    filename_start=start,
                    filename_end=end,
                    validation=item.validation,
                )
                item.duplicate = dup

                if dup.state == DuplicateState.CONFIRMED_DUPLICATE:
                    st = "blocked_duplicate"
                else:
                    st = "validated"

                rid = ing_store.insert_registry_attempt(
                    file_name=item.name,
                    file_path=str(item.path),
                    file_sha256=item.sha256,
                    filename_start_date=start,
                    filename_end_date=end,
                    release_count=item.validation.release_count,
                    eligible_release_count=item.validation.eligible_count,
                    sample_ocids=sample_str or None,
                    duplicate_state=dup.state.value,
                    duplicate_reason=dup.reason,
                    validation_note=item.validation.message,
                    status=st,
                )
                item.registry_row_id = rid

                self.progress.emit(i + 1, n, item.name)

            self.log_line.emit("Validation finished.")
        except Exception as e:
            log.exception("Validate worker failed")
            self.log_line.emit(f"Validation error: {e}")
        finally:
            conn.close()
        self.finished_ok.emit()


class ImportWorker(QThread):
    log_line = Signal(str)
    """current = files fully done, total = files to import, detail = file name or status text."""
    progress = Signal(int, int, str)
    finished_ok = Signal()

    def __init__(self, items: list[FileQueueItem], profile: ConnectionProfile, password: str) -> None:
        super().__init__()
        self.items = items
        self.profile = profile
        self.password = password

    def run(self) -> None:
        conn = connect(self.profile, self.password)
        try:
            cur = conn.cursor()
            engine = LegacyIngestionEngine()
            engine.ensure_schema(cur)
            conn.commit()

            path_map: dict[Path, FileQueueItem] = {i.path.resolve(): i for i in self.items}
            ordered = sorted_json_paths(list(path_map.keys()))

            for item in self.items:
                item.import_status = ""
                item.import_error = ""

            to_run: list[FileQueueItem] = []
            for path in ordered:
                item = path_map[path.resolve()]
                if not item.validation or not item.validation.ok:
                    continue
                if item.duplicate and item.duplicate.state == DuplicateState.CONFIRMED_DUPLICATE:
                    continue
                if (
                    item.duplicate
                    and item.duplicate.state == DuplicateState.LIKELY_DUPLICATE
                    and not item.user_override_duplicate
                ):
                    item.import_status = "skipped (confirm duplicate override)"
                    continue
                if item.registry_row_id is None or item.registry_row_id < 0:
                    item.import_status = "skipped (run Validate first)"
                    continue
                to_run.append(item)

            total_imp = len(to_run)
            if total_imp == 0:
                self.progress.emit(0, 1, "No files to import (validate first or check duplicates / skips).")
            else:
                self.progress.emit(0, total_imp, "Preparing import…")

            for idx, item in enumerate(to_run, start=1):
                self.progress.emit(idx - 1, total_imp, item.name)
                self.log_line.emit(f"Importing ({idx}/{total_imp}): {item.name}")
                log.info("Import started: %s", item.name)
                ing_store.update_registry_row(item.registry_row_id, status="importing")

                try:
                    result = engine.import_one_file(
                        cur,
                        item.path,
                        progress_callback=self.log_line.emit,
                    )
                    if result.success:
                        conn.commit()
                        stats = result.stats or {}
                        ing_store.update_registry_row(
                            item.registry_row_id,
                            status="imported",
                            import_completed_at=True,
                            imported_releases=stats.get("imported"),
                            skipped_ineligible=stats.get("skipped_ineligible"),
                        )
                        item.import_status = f"imported ({stats.get('imported', 0)} releases)"
                    else:
                        conn.rollback()
                        ing_store.update_registry_row(
                            item.registry_row_id,
                            status="import_failed",
                            error_message=(result.error_message or "")[:4000],
                            import_completed_at=True,
                        )
                        item.import_status = "failed"
                        item.import_error = result.error_message or ""
                except Exception as ex:
                    log.exception("Import exception")
                    conn.rollback()
                    ing_store.update_registry_row(
                        item.registry_row_id,
                        status="import_failed",
                        error_message=str(ex)[:4000],
                        import_completed_at=True,
                    )
                    item.import_status = "failed"
                    item.import_error = str(ex)

                self.progress.emit(idx, total_imp, item.name)

            self.log_line.emit("Import batch finished.")
        except Exception as e:
            log.exception("Import worker failed")
            self.log_line.emit(f"Import error: {e}")
        finally:
            conn.close()
        self.finished_ok.emit()
