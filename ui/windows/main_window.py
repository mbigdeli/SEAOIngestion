"""Main desktop workflow: connect, queue, validate, import, history."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from adapters.database.connection import connect, test_connection
from adapters.database.odbc_driver import materialize_profile_with_resolved_driver
from adapters.filesystem import ingestion_registry_store as ing_store
from core.models.queue_item import FileQueueItem
from core.services.file_ordering import extract_date_from_filename
from infrastructure.config.profiles import ConnectionProfile, load_profile
from infrastructure.config.session_prefs import get_last_profile_id
from infrastructure.secrets.keyring_store import get_password
from ui.windows.connection_dialog import ConnectionDialog
from ui.workers.validate_import_workers import ImportWorker, ValidateWorker

log = logging.getLogger(__name__)

_HISTORY_PATH_ROLE = Qt.ItemDataRole.UserRole

# Données Québec — SEAO open dataset (JSON exports)
SEAO_OPEN_DATA_URL = (
    "https://www.donneesquebec.ca/recherche/dataset/systeme-electronique-dappel-doffres-seao"
)


def _format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("SEAO Desktop Ingestion Manager")
        self.resize(1280, 760)
        self.setAcceptDrops(True)

        self._profile: ConnectionProfile | None = None
        self._password: str | None = None
        self._queue: list[Path] = []
        self._items: dict[str, FileQueueItem] = {}
        self._history_rows: list[dict] = []
        self._imported_rows: list[dict] = []
        self._progress_phase = ""

        self._status = QLabel("Not connected.")
        self._progress_label = QLabel("")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(True)
        self._progress_bar.setVisible(False)
        self._progress_label.setVisible(False)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(5000)

        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels(
            [
                "Override dup.",
                "File",
                "Path",
                "Size",
                "Date range",
                "Name pattern",
                "SHA-256 (prefix)",
                "Validation",
                "Duplicate",
                "Import",
            ]
        )
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        btn_row = QHBoxLayout()
        self._btn_connect = QPushButton("Connect…")
        self._btn_connect.clicked.connect(self._on_connect)
        self._btn_add = QPushButton("Add JSON files…")
        self._btn_add.clicked.connect(self._on_add_files)
        self._btn_remove = QPushButton("Remove selected")
        self._btn_remove.clicked.connect(self._on_remove)
        self._btn_validate = QPushButton("Validate (with DB)")
        self._btn_validate.clicked.connect(self._on_validate)
        self._btn_import = QPushButton("Import sorted queue")
        self._btn_import.clicked.connect(self._on_import)
        self._btn_history = QPushButton("Refresh history")
        self._btn_history.clicked.connect(self._on_refresh_history)
        self._btn_imported = QPushButton("Refresh imported files")
        self._btn_imported.clicked.connect(self._on_refresh_imported_summary)
        self._btn_copy_log = QPushButton("Copy log")
        self._btn_copy_log.clicked.connect(self._on_copy_log)
        self._btn_seao_data_help = QPushButton("SEAO open data (help)…")
        self._btn_seao_data_help.setToolTip(
            "Where to download new SEAO JSON files (Données Québec)"
        )
        self._btn_seao_data_help.clicked.connect(self._on_seao_open_data_help)
        for b in (
            self._btn_connect,
            self._btn_add,
            self._btn_remove,
            self._btn_validate,
            self._btn_import,
            self._btn_history,
            self._btn_imported,
            self._btn_copy_log,
        ):
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        btn_row.addWidget(self._btn_seao_data_help)

        self._imported_table = QTableWidget(0, 4)
        self._imported_table.setHorizontalHeaderLabels(
            ["File name", "Last import (UTC)", "Releases imported", "SHA-256 (prefix)"]
        )
        self._imported_table.horizontalHeader().setStretchLastSection(True)
        self._imported_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._imported_hint = QLabel(
            "Successful imports from the local ingestion log on this computer (distinct file names). "
            "Click Refresh imported files to load."
        )
        self._imported_hint.setWordWrap(True)

        self._history_table = QTableWidget(0, 6)
        self._history_table.setHorizontalHeaderLabels(
            ["id", "file", "sha (prefix)", "status", "duplicate", "created"]
        )
        self._history_table.horizontalHeader().setStretchLastSection(True)
        self._history_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        hist_filter_row = QHBoxLayout()
        hist_filter_row.addWidget(QLabel("Filter:"))
        self._history_filter = QLineEdit()
        self._history_filter.setPlaceholderText("Filter by file name, status, id…")
        self._history_filter.textChanged.connect(self._on_history_filter_changed)
        hist_filter_row.addWidget(self._history_filter, 1)
        self._btn_requeue = QPushButton("Re-queue selected (by saved path)")
        self._btn_requeue.clicked.connect(self._on_requeue_from_history)
        hist_filter_row.addWidget(self._btn_requeue)

        tabs = QTabWidget()
        work = QWidget()
        wlay = QVBoxLayout(work)
        wlay.addWidget(self._table)
        tabs.addTab(work, "Queue")
        imp_tab = QWidget()
        imp_lay = QVBoxLayout(imp_tab)
        imp_lay.addWidget(self._imported_hint)
        imp_lay.addWidget(self._imported_table)
        tabs.addTab(imp_tab, "Imported files (DB)")
        hlay = QVBoxLayout()
        hlay.addLayout(hist_filter_row)
        hlay.addWidget(self._history_table)
        hist = QWidget()
        hist.setLayout(hlay)
        tabs.addTab(hist, "Import history")

        splitter = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        top_l = QVBoxLayout(top)
        top_l.addWidget(self._status)
        prog_row = QVBoxLayout()
        prog_row.addWidget(self._progress_label)
        prog_row.addWidget(self._progress_bar)
        top_l.addLayout(prog_row)
        top_l.addLayout(btn_row)
        top_l.addWidget(tabs)
        splitter.addWidget(top)
        splitter.addWidget(self._log)
        splitter.setSizes([560, 200])

        self._footer = QLabel(
            'Made by <a href="https://www.linkedin.com/in/mobigdeli/">Mohamad Bigdeli</a>'
        )
        self._footer.setOpenExternalLinks(True)
        self._footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._footer.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self._footer.setStyleSheet("color: palette(mid); font-size: 11px; padding: 2px;")

        lay = QVBoxLayout(self)
        lay.addWidget(splitter)
        lay.addWidget(self._footer)

        self._table.itemChanged.connect(self._on_table_item_changed)
        self._active_worker: ValidateWorker | ImportWorker | None = None
        self._session_restore_done = False
        self._then_import_after_validate = False

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._session_restore_done:
            return
        self._session_restore_done = True
        self._restore_last_session()
        if self._profile is None:
            self._on_refresh_history()
            self._on_refresh_imported_summary()

    def _restore_last_session(self) -> None:
        pid = get_last_profile_id()
        if not pid:
            return
        p0 = load_profile(pid)
        if not p0:
            self._status.setText(
                f"Last used profile «{pid}» has no saved file — click Connect… to set up."
            )
            return
        pw = get_password(pid)
        if not pw:
            self._status.setText(
                f"Profile «{p0.profile_id}» found; password not in keyring — click Connect…"
            )
            return
        p = materialize_profile_with_resolved_driver(p0)
        if not p:
            self._status.setText("No SQL Server ODBC driver — complete Environment check first.")
            return
        r = test_connection(p, pw)
        if not r.ok:
            self._status.setText("Saved session could not connect — click Connect… to fix.")
            self._append_log(f"Restore session failed: {r.message}")
            return
        self._profile = p
        self._password = pw
        self._status.setText(
            f"Connected (restored): {p.profile_id} → {p.server}/{p.database}"
        )
        self._on_refresh_imported_summary()
        self._on_refresh_history()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if not local:
                continue
            path = Path(local)
            if path.is_file() and path.suffix.lower() == ".json":
                if path not in self._queue:
                    self._queue.append(path)
        self._rebuild_table()
        event.acceptProposedAction()

    def _append_log(self, text: str) -> None:
        self._log.appendPlainText(text)
        log.info(text)

    def _on_copy_log(self) -> None:
        QApplication.clipboard().setText(self._log.toPlainText())
        self._append_log("(Log copied to clipboard.)")

    def _on_seao_open_data_help(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("SEAO open data — help")
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)

        intro = QLabel(
            "Download up-to-date SEAO (Système électronique d’appel d’offres) JSON exports from the "
            "Québec open data catalogue. After downloading, add those files here; once you validate and "
            "import, the data is written to your SQL Server database."
        )
        intro.setWordWrap(True)

        link_lbl = QLabel(
            f'<a href="{SEAO_OPEN_DATA_URL}">'
            "Données Québec — Système électronique d’appel d’offres (SEAO)"
            "</a>"
        )
        link_lbl.setOpenExternalLinks(True)
        link_lbl.setWordWrap(True)
        link_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )

        steps = QLabel(
            "<b>Quick workflow</b><br><br>"
            "1) Open the link above and download the JSON file(s) you need.<br>"
            "2) Click <b>Add JSON files…</b> or drag and drop files onto this window.<br>"
            "3) Use <b>Connect…</b> to sign in to SQL Server.<br>"
            "4) Run <b>Validate (with DB)</b> (duplicate checks against the DB and a local log).<br>"
            "5) If nothing is blocked, run <b>Import sorted queue</b>.<br><br>"
            "<small>If a file is flagged as a likely duplicate, use <b>Override dup.</b> only when you "
            "intentionally want to proceed.</small>"
        )
        steps.setWordWrap(True)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)

        lay.addWidget(intro)
        lay.addWidget(link_lbl)
        lay.addWidget(steps)
        lay.addLayout(btn_row)
        dlg.exec()

    def _on_connect(self) -> None:
        dlg = ConnectionDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out = dlg.outcome()
        if not out:
            return
        self._profile, self._password = out
        self._status.setText(
            f"Connected profile: {self._profile.profile_id} → {self._profile.server}/{self._profile.database}"
        )
        self._on_refresh_imported_summary()
        self._on_refresh_history()

    def _hide_progress(self) -> None:
        self._progress_bar.setVisible(False)
        self._progress_label.setVisible(False)
        self._progress_bar.setRange(0, 1)
        self._progress_bar.setValue(0)
        self._progress_label.setText("")
        self._progress_phase = ""

    def _on_worker_progress(self, current: int, total: int, detail: str) -> None:
        self._progress_bar.setVisible(True)
        self._progress_label.setVisible(True)
        t = max(total, 1)
        if self._progress_phase == "validate":
            title = "Validation"
        elif self._progress_phase == "import":
            title = "Import"
        else:
            title = "Working"

        if "No files to import" in detail:
            self._progress_bar.setRange(0, t)
            self._progress_bar.setValue(0)
            self._progress_label.setText(f"{title}: {detail}")
            return

        if detail.startswith("Starting validation") or detail.startswith("Preparing import"):
            # Qt: min == max == 0 => busy / indeterminate (not a false 0% freeze)
            self._progress_bar.setRange(0, 0)
            self._progress_label.setText(f"{title}: {detail}")
            return

        # Per-file steps do not report sub-progress; while current < t the worker is busy on one file.
        if self._progress_phase in ("validate", "import") and t >= 1:
            if current < t:
                self._progress_bar.setRange(0, 0)
                if self._progress_phase == "import":
                    hint = (
                        " SQL import runs as one long transaction; large weekly files often take many minutes. "
                        "If unsure, open %LOCALAPPDATA%\\SEAOIngestion\\logs\\seao_ingestion.log (file grows while working)."
                    )
                else:
                    hint = " Large JSON can take noticeable time to read, hash, and check against the database."
                self._progress_label.setText(
                    f"{title} — file {current + 1} of {t}: {detail}. "
                    f"Busy indicator (not stuck at 0%); {current}/{t} file(s) done when this step finishes.{hint}"
                )
                return
            self._progress_bar.setRange(0, t)
            self._progress_bar.setValue(t)
            self._progress_label.setText(
                f"{title} — finished all {t} file(s). Last: {detail}. You can use Validate / Import again."
            )
            return

        self._progress_bar.setRange(0, t)
        self._progress_bar.setValue(min(max(current, 0), t))
        if current <= 0:
            self._progress_label.setText(f"{title}: {detail}")
        else:
            self._progress_label.setText(f"{title}: {detail}")

    def _item_for_path(self, path: Path) -> FileQueueItem:
        key = str(path.resolve())
        if key not in self._items:
            self._items[key] = FileQueueItem(path=path)
        return self._items[key]

    def _file_size_bytes(self, path: Path) -> int | None:
        try:
            return path.stat().st_size
        except OSError:
            return None

    def _on_add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select SEAO JSON files",
            "",
            "JSON files (*.json);;All files (*.*)",
        )
        for p in paths:
            path = Path(p)
            if path not in self._queue:
                self._queue.append(path)
        self._rebuild_table()

    def _on_remove(self) -> None:
        rows = sorted({i.row() for i in self._table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self._queue):
                path = self._queue.pop(r)
                self._items.pop(str(path.resolve()), None)
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self._table.blockSignals(True)
        self._table.setRowCount(0)
        for path in self._queue:
            item = self._item_for_path(path)
            row = self._table.rowCount()
            self._table.insertRow(row)

            ov = QTableWidgetItem()
            ov.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            ov.setCheckState(
                Qt.CheckState.Checked if item.user_override_duplicate else Qt.CheckState.Unchecked
            )
            self._table.setItem(row, 0, ov)

            self._table.setItem(row, 1, QTableWidgetItem(item.name))

            self._table.setItem(row, 2, QTableWidgetItem(str(path.resolve())))

            sz = self._file_size_bytes(path)
            self._table.setItem(row, 3, QTableWidgetItem(_format_file_size(sz) if sz is not None else "—"))

            start, end = extract_date_from_filename(item.name)
            dr = ""
            if start and end:
                dr = f"{start} – {end}"
            self._table.setItem(row, 4, QTableWidgetItem(dr))

            if start and end:
                pattern_cell = "Matches _YYYYMMDD_YYYYMMDD_.json"
            else:
                pattern_cell = "⚠ No _YYYYMMDD_YYYYMMDD_.json — ordering may differ from monthly exports"
            self._table.setItem(row, 5, QTableWidgetItem(pattern_cell))

            hp = (item.sha256[:16] + "…") if item.sha256 else ""
            self._table.setItem(row, 6, QTableWidgetItem(hp))

            val = ""
            if item.validation:
                val = "OK" if item.validation.ok else "FAIL"
                val += f" — {item.validation.message[:80]}"
            self._table.setItem(row, 7, QTableWidgetItem(val))

            dup = ""
            if item.duplicate:
                dup = f"{item.duplicate.state.value}: {item.duplicate.reason[:80]}"
            self._table.setItem(row, 8, QTableWidgetItem(dup))

            imp = item.import_status or ""
            if item.import_error:
                imp += f" ({item.import_error[:60]})"
            self._table.setItem(row, 9, QTableWidgetItem(imp))

        self._table.blockSignals(False)

    def _on_table_item_changed(self, table_item: QTableWidgetItem) -> None:
        if table_item.column() != 0:
            return
        row = table_item.row()
        if row < 0 or row >= len(self._queue):
            return
        path = self._queue[row]
        it = self._item_for_path(path)
        it.user_override_duplicate = table_item.checkState() == Qt.CheckState.Checked

    def _gather_queue_items(self) -> list[FileQueueItem]:
        return [self._item_for_path(p) for p in self._queue]

    @staticmethod
    def _queue_items_need_validation(items: list[FileQueueItem]) -> bool:
        """Import needs a validation pass (DB duplicate checks) and a local log row id."""
        for item in items:
            if item.validation is None or not item.validation.ok:
                return True
            if item.registry_row_id is None or item.registry_row_id < 0:
                return True
        return False

    def _on_validate(self) -> None:
        if not self._profile or self._password is None:
            QMessageBox.warning(self, "Validate", "Connect to the database first.")
            return
        if not self._queue:
            QMessageBox.information(self, "Validate", "Add files to the queue first.")
            return
        if self._active_worker:
            QMessageBox.information(self, "Busy", "A background job is already running.")
            return

        self._then_import_after_validate = False
        self._start_validate_worker()

    def _start_validate_worker(self) -> None:
        items = self._gather_queue_items()
        self._btn_validate.setEnabled(False)
        self._btn_import.setEnabled(False)
        w = ValidateWorker(items, self._profile, self._password)
        self._active_worker = w
        self._progress_phase = "validate"
        w.log_line.connect(self._append_log)
        w.progress.connect(self._on_worker_progress)
        w.finished_ok.connect(self._on_validate_finished)
        w.start()

    def _on_validate_finished(self) -> None:
        self._hide_progress()
        self._active_worker = None
        self._rebuild_table()
        if self._then_import_after_validate:
            self._then_import_after_validate = False
            if not self._profile or self._password is None:
                self._btn_validate.setEnabled(True)
                self._btn_import.setEnabled(True)
                return
            self._append_log("Validation done — starting import for eligible files.")
            self._start_import_worker()
            return
        self._btn_validate.setEnabled(True)
        self._btn_import.setEnabled(True)

    def _on_import(self) -> None:
        if not self._profile or self._password is None:
            QMessageBox.warning(self, "Import", "Connect to the database first.")
            return
        if not self._queue:
            QMessageBox.information(self, "Import", "Add files to the queue first.")
            return
        if self._active_worker:
            QMessageBox.information(self, "Busy", "A background job is already running.")
            return

        items = self._gather_queue_items()
        if self._queue_items_need_validation(items):
            self._append_log(
                "Import requires a prior «Validate (with DB)» pass (duplicate checks + local log). "
                "Running validation now, then import will start automatically."
            )
            self._then_import_after_validate = True
            self._start_validate_worker()
            return

        self._start_import_worker()

    def _start_import_worker(self) -> None:
        items = self._gather_queue_items()
        self._btn_validate.setEnabled(False)
        self._btn_import.setEnabled(False)
        w = ImportWorker(items, self._profile, self._password)
        self._active_worker = w
        self._progress_phase = "import"
        w.log_line.connect(self._append_log)
        w.progress.connect(self._on_worker_progress)
        w.finished_ok.connect(self._on_import_finished)
        w.start()

    def _on_import_finished(self) -> None:
        self._hide_progress()
        self._btn_validate.setEnabled(True)
        self._btn_import.setEnabled(True)
        self._active_worker = None
        self._rebuild_table()
        self._on_refresh_history()
        self._on_refresh_imported_summary()

    def _history_filter_text(self) -> str:
        return self._history_filter.text().strip().lower()

    def _on_history_filter_changed(self) -> None:
        self._render_history_table()

    def _render_history_table(self) -> None:
        needle = self._history_filter_text()
        self._history_table.setRowCount(0)
        for r in self._history_rows:
            hay = " ".join(
                str(r.get(k, "") or "")
                for k in (
                    "id",
                    "file_name",
                    "file_path",
                    "status",
                    "duplicate_state",
                    "error_message",
                )
            ).lower()
            if needle and needle not in hay:
                continue
            row = self._history_table.rowCount()
            self._history_table.insertRow(row)
            sha = str(r.get("file_sha256") or "")
            id_item = QTableWidgetItem(str(r.get("id", "")))
            fp = r.get("file_path")
            if fp:
                id_item.setData(_HISTORY_PATH_ROLE, str(fp))
            self._history_table.setItem(row, 0, id_item)
            self._history_table.setItem(row, 1, QTableWidgetItem(str(r.get("file_name", ""))))
            self._history_table.setItem(row, 2, QTableWidgetItem((sha[:16] + "…") if sha else ""))
            self._history_table.setItem(row, 3, QTableWidgetItem(str(r.get("status", ""))))
            self._history_table.setItem(row, 4, QTableWidgetItem(str(r.get("duplicate_state") or "")))
            self._history_table.setItem(row, 5, QTableWidgetItem(str(r.get("created_at") or "")))

    def _on_requeue_from_history(self) -> None:
        rows = sorted({i.row() for i in self._history_table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "Re-queue", "Select one or more rows in Import history.")
            return
        added = 0
        missing = 0
        for r in rows:
            it = self._history_table.item(r, 0)
            if not it:
                continue
            raw = it.data(_HISTORY_PATH_ROLE)
            if not raw:
                missing += 1
                continue
            path = Path(str(raw))
            if not path.is_file():
                missing += 1
                continue
            if path not in self._queue:
                self._queue.append(path)
                added += 1
        self._rebuild_table()
        msg = f"Added {added} file(s) to the queue."
        if missing:
            msg += f" {missing} row(s) had no path or file missing on disk."
        self._append_log(msg)
        if missing and not added:
            QMessageBox.warning(self, "Re-queue", msg)
        elif missing:
            QMessageBox.information(self, "Re-queue", msg)

    def _on_refresh_history(self) -> None:
        try:
            self._history_rows = ing_store.fetch_recent_history(limit=200)
        except Exception as e:
            self._append_log(f"History refresh failed: {e}")
            return

        self._render_history_table()

    def _on_refresh_imported_summary(self) -> None:
        try:
            self._imported_rows = ing_store.fetch_imported_files_summary(limit=500)
        except Exception as e:
            self._append_log(f"Imported-files summary failed: {e}")
            self._imported_rows = []
        n = len(self._imported_rows)
        self._imported_hint.setText(
            f"Distinct file names with status «imported» in the local log (newest first, showing {n}, max 500)."
        )
        self._render_imported_table()

    def _render_imported_table(self) -> None:
        self._imported_table.setRowCount(0)
        for r in self._imported_rows:
            row = self._imported_table.rowCount()
            self._imported_table.insertRow(row)
            self._imported_table.setItem(row, 0, QTableWidgetItem(str(r.get("file_name", ""))))
            lia = r.get("last_import_at")
            self._imported_table.setItem(row, 1, QTableWidgetItem(str(lia) if lia is not None else ""))
            ir = r.get("imported_releases")
            self._imported_table.setItem(row, 2, QTableWidgetItem("" if ir is None else str(ir)))
            sha = str(r.get("file_sha256") or "")
            self._imported_table.setItem(row, 3, QTableWidgetItem((sha[:16] + "…") if sha else ""))
