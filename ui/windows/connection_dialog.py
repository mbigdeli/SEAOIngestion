"""Database connection and profile save (password via keyring only)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from adapters.database.connection import test_connection
from adapters.database.odbc_driver import resolve_sql_server_odbc_driver
from infrastructure.config.profiles import ConnectionProfile, list_profile_ids, load_profile
from infrastructure.config.session_prefs import get_last_profile_id, set_last_profile_id
from infrastructure.secrets.keyring_store import get_password, save_password


class ConnectionDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Database connection")
        self._profile: ConnectionProfile | None = None
        self._password: str | None = None
        self._resolved_driver: str | None = None

        self._profile_combo = QComboBox()
        self._profile_combo.setEditable(True)
        self._profile_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._reload_profiles()

        self._server = QLineEdit()
        self._database = QLineEdit()
        self._username = QLineEdit()
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self._driver_name = QLabel()
        self._driver_name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._driver_note = QLabel()
        self._driver_note.setWordWrap(True)
        self._driver_note.setStyleSheet("color: palette(mid);")

        self._encrypt = QCheckBox("Encrypt connection")
        self._encrypt.setChecked(True)
        self._trust_cert = QCheckBox("Trust server certificate")
        self._trust_cert.setChecked(False)
        self._timeout_sec = QSpinBox()
        self._timeout_sec.setRange(5, 600)
        self._timeout_sec.setValue(30)
        self._timeout_sec.setSuffix(" s")

        load_btn = QPushButton("Load profile")
        load_btn.clicked.connect(self._load_selected_profile)
        row = QHBoxLayout()
        row.addWidget(self._profile_combo, 1)
        row.addWidget(load_btn)

        form = QFormLayout()
        form.addRow("Profile name", row)
        form.addRow("Server", self._server)
        form.addRow("Database", self._database)
        form.addRow("Username", self._username)
        form.addRow("Password", self._password_edit)
        form.addRow("ODBC driver (auto)", self._driver_name)
        form.addRow("", self._driver_note)
        form.addRow("", self._encrypt)
        form.addRow("", self._trust_cert)
        form.addRow("Connection timeout", self._timeout_sec)

        test_btn = QPushButton("Test connection")
        test_btn.clicked.connect(self._on_test)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(test_btn)
        layout.addWidget(buttons)

        self.resize(520, 440)
        self._prefill_last_profile()

    def _prefill_last_profile(self) -> None:
        pid = get_last_profile_id()
        if not pid:
            return
        self._profile_combo.setCurrentText(pid)
        p = load_profile(pid)
        if not p:
            return
        self._profile_combo.setCurrentText(p.profile_id)
        self._server.setText(p.server)
        self._database.setText(p.database)
        self._username.setText(p.username)
        self._encrypt.setChecked(p.encrypt)
        self._trust_cert.setChecked(p.trust_server_certificate)
        self._timeout_sec.setValue(max(5, min(600, p.connection_timeout_sec)))
        self._sync_driver_from_system(p.driver)
        pw = get_password(p.profile_id)
        if pw:
            self._password_edit.setText(pw)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        p = load_profile(self._current_profile_id())
        self._sync_driver_from_system(p.driver if p else None)

    def _sync_driver_from_system(self, saved_driver_hint: str | None) -> None:
        res = resolve_sql_server_odbc_driver(saved_driver_hint)
        self._resolved_driver = res.driver_name
        if res.driver_name:
            self._driver_name.setText(res.driver_name)
            self._driver_name.setStyleSheet("font-weight: 600;")
        else:
            self._driver_name.setText("(no SQL Server ODBC driver detected)")
            self._driver_name.setStyleSheet("color: #b71c1c; font-weight: 600;")
        self._driver_note.setText(res.explanation)

    def _reload_profiles(self) -> None:
        self._profile_combo.clear()
        for pid in list_profile_ids():
            self._profile_combo.addItem(pid)

    def _current_profile_id(self) -> str:
        return self._profile_combo.currentText().strip() or "default"

    def _load_selected_profile(self) -> None:
        pid = self._current_profile_id()
        p = load_profile(pid)
        if not p:
            QMessageBox.information(self, "Profile", f"No saved profile named '{pid}'.")
            self._sync_driver_from_system(None)
            return
        self._profile_combo.setCurrentText(p.profile_id)
        self._server.setText(p.server)
        self._database.setText(p.database)
        self._username.setText(p.username)
        self._encrypt.setChecked(p.encrypt)
        self._trust_cert.setChecked(p.trust_server_certificate)
        self._timeout_sec.setValue(max(5, min(600, p.connection_timeout_sec)))
        self._sync_driver_from_system(p.driver)
        pw = get_password(p.profile_id)
        if pw:
            self._password_edit.setText(pw)

    def _build_profile(self) -> ConnectionProfile | None:
        if not self._resolved_driver:
            return None
        return ConnectionProfile(
            profile_id=self._current_profile_id(),
            server=self._server.text().strip(),
            database=self._database.text().strip(),
            username=self._username.text().strip(),
            driver=self._resolved_driver,
            encrypt=self._encrypt.isChecked(),
            trust_server_certificate=self._trust_cert.isChecked(),
            connection_timeout_sec=int(self._timeout_sec.value()),
        )

    def _on_test(self) -> None:
        p = self._build_profile()
        if not p:
            QMessageBox.warning(
                self,
                "ODBC driver",
                "No usable Microsoft SQL Server ODBC driver was found on this computer.",
            )
            return
        pw = self._password_edit.text()
        r = test_connection(p, pw)
        if r.ok:
            QMessageBox.information(self, "Connection", r.message)
        else:
            QMessageBox.warning(self, "Connection", r.message)

    def _on_accept(self) -> None:
        p = self._build_profile()
        if not p:
            QMessageBox.warning(
                self,
                "ODBC driver",
                "No usable Microsoft SQL Server ODBC driver was found on this computer.",
            )
            return
        pw = self._password_edit.text()
        r = test_connection(p, pw)
        if not r.ok:
            QMessageBox.warning(self, "Connection", r.message)
            return
        p.save_public_fields()
        save_password(p.profile_id, pw)
        set_last_profile_id(p.profile_id)
        self._profile = p
        self._password = pw
        self.accept()

    def outcome(self) -> tuple[ConnectionProfile, str] | None:
        if self._profile and self._password is not None:
            return self._profile, self._password
        return None
