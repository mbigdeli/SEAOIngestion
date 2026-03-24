"""Startup environment checklist: green/red status and background Install actions."""

from __future__ import annotations

import logging
import shutil
import sys

from PySide6.QtCore import QProcess, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from infrastructure.runtime_checks import (
    MS_ODBC_DOWNLOAD_URL,
    WINGET_ODBC_PACKAGE_ID,
    AutoFixKind,
    EnvironmentCheckRow,
    environment_ready,
    evaluate_environment,
)

log = logging.getLogger(__name__)

_STYLE_OK = "color: #1b5e20; font-weight: 600;"
_STYLE_BAD = "color: #b71c1c; font-weight: 600;"


class EnvironmentSetupDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("SEAO Ingestion — environment check")
        self.resize(700, 520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        self._proc: QProcess | None = None
        self._last_install_was_pip = False
        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("Environment status")
        tf = title.font()
        tf.setPointSize(tf.pointSize() + 1)
        tf.setBold(True)
        title.setFont(tf)

        intro = QLabel(
            "Green means the check passed. If something is missing, click Install — "
            "work runs in the background here (SQL Server ODBC may trigger one Windows permission prompt)."
        )
        intro.setWordWrap(True)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._rows_host)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setPlaceholderText("Install output appears here…")
        self._log.setMaximumBlockCount(4000)
        self._log.setMinimumHeight(120)

        btn_row = QHBoxLayout()
        self._recheck_btn = QPushButton("Recheck now")
        self._recheck_btn.clicked.connect(self._refresh)
        self._docs_btn = QPushButton("ODBC driver docs (browser)")
        self._docs_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MS_ODBC_DOWNLOAD_URL)))
        btn_row.addWidget(self._recheck_btn)
        btn_row.addWidget(self._docs_btn)
        btn_row.addStretch()

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        ok_btn = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("Continue to application")
        self._buttons.accepted.connect(self._on_accept)
        self._buttons.rejected.connect(self._on_dialog_cancel)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(intro)
        root.addWidget(scroll, 1)
        root.addWidget(QLabel("Background tasks log:"))
        root.addWidget(self._log)
        root.addLayout(btn_row)
        root.addWidget(self._buttons)

        self._refresh()

    def _append_log(self, text: str) -> None:
        t = text.rstrip()
        if t:
            self._log.appendPlainText(t)
            log.info("[env-setup] %s", t)

    def _set_busy(self, busy: bool) -> None:
        self._recheck_btn.setEnabled(not busy)
        self._docs_btn.setEnabled(not busy)
        for w in self._rows_host.findChildren(QPushButton):
            w.setEnabled(not busy)
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            not busy and environment_ready(evaluate_environment())
        )

    def _refresh(self) -> None:
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        data = evaluate_environment()
        for row in data:
            self._rows_layout.addWidget(self._make_row_widget(row))
        self._rows_layout.addStretch()

        ok = environment_ready(data)
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)

    def _on_dialog_cancel(self) -> None:
        if self._proc is not None and self._proc.state() == QProcess.ProcessState.Running:
            self._proc.kill()
            self._proc.waitForFinished(5000)
        self.reject()

    def _make_row_widget(self, row: EnvironmentCheckRow) -> QWidget:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        fl = QVBoxLayout(frame)

        top = QHBoxLayout()
        status = QLabel("Ready" if row.ok else "Missing")
        status.setStyleSheet(_STYLE_OK if row.ok else _STYLE_BAD)
        title = QLabel(row.label)
        f = title.font()
        f.setBold(True)
        title.setFont(f)
        top.addWidget(status)
        top.addWidget(title)
        top.addStretch()

        install = QPushButton("Install…")
        install.setVisible(bool(row.fix) and not row.ok)
        if row.fix == AutoFixKind.PIP_CORE:
            install.clicked.connect(self._start_pip_core)
        elif row.fix == AutoFixKind.WINGET_ODBC:
            install.clicked.connect(self._start_winget_odbc)
        top.addWidget(install)

        detail = QLabel(row.detail)
        detail.setWordWrap(True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        fl.addLayout(top)
        fl.addWidget(detail)
        return frame

    @Slot(int, QProcess.ExitStatus)
    def _on_proc_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._set_busy(False)
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        out = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        err = bytes(proc.readAllStandardError()).decode(errors="replace")
        if out.strip():
            self._append_log(out)
        if err.strip():
            self._append_log(err)
        st = "finished" if exit_status == QProcess.ExitStatus.NormalExit else "crashed"
        self._append_log(f"— Process {st}, exit code {exit_code}.")
        if exit_code != 0:
            QMessageBox.warning(
                self,
                "Install",
                "The install command did not complete successfully. See the log above. "
                "You may need to run as administrator or install manually.",
            )
        elif self._last_install_was_pip:
            self._append_log(
                "If packages still show as missing, fully quit and restart this application."
            )
        self._last_install_was_pip = False
        self._refresh()

    def _start_pip_core(self) -> None:
        if self._proc is not None:
            return
        self._append_log("Starting: pip install pyodbc keyring …")
        self._last_install_was_pip = True
        self._set_busy(True)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_proc_out)
        proc.finished.connect(self._on_proc_finished)
        self._proc = proc
        proc.start(
            sys.executable,
            [
                "-m",
                "pip",
                "install",
                "--upgrade",
                "pyodbc>=5.0.0",
                "keyring>=25.0.0",
            ],
        )

    def _start_winget_odbc(self) -> None:
        if self._proc is not None:
            return
        winget = shutil.which("winget")
        if not winget:
            self._append_log("winget not found on PATH. Open the docs button and install the driver manually.")
            QMessageBox.information(
                self,
                "winget",
                "winget was not found. Use «ODBC driver docs» to download the Microsoft installer, "
                "then click Recheck now.",
            )
            return
        self._append_log(f"Starting: winget install {WINGET_ODBC_PACKAGE_ID} …")
        self._set_busy(True)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_proc_out)
        proc.finished.connect(self._on_proc_finished)
        self._proc = proc
        proc.start(
            winget,
            [
                "install",
                "--id",
                WINGET_ODBC_PACKAGE_ID,
                "-e",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
        )

    def _on_proc_out(self) -> None:
        if self._proc is None:
            return
        chunk = bytes(self._proc.readAllStandardOutput()).decode(errors="replace")
        if chunk.strip():
            self._append_log(chunk.rstrip())

    def _on_accept(self) -> None:
        if environment_ready(evaluate_environment()):
            self.accept()
