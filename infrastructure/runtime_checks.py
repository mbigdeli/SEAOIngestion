"""Runtime prerequisite detection (kept free of UI imports)."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import Enum
# Same idea as installer/windows/check_odbc_driver.ps1
_SQL_SERVER_ODBC_RE = re.compile(r"ODBC Driver .* for SQL Server", re.IGNORECASE)

MS_ODBC_DOWNLOAD_URL = "https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server"

WINGET_ODBC_PACKAGE_ID = "Microsoft.SQLServer.ODBCDriver.18"


class AutoFixKind(str, Enum):
    """How the UI can try to fix a failed check (best-effort; may require UAC / network)."""

    PIP_CORE = "pip_core"  # pyodbc + keyring
    WINGET_ODBC = "winget_odbc"


@dataclass(frozen=True)
class EnvironmentCheckRow:
    key: str
    label: str
    ok: bool
    detail: str
    fix: AutoFixKind | None


def evaluate_environment() -> list[EnvironmentCheckRow]:
    """Return one row per check; order is fixed for stable UI."""
    rows: list[EnvironmentCheckRow] = []

    pyodbc_mod = None
    try:
        import pyodbc as pyodbc_mod  # noqa: PLC0415
    except ImportError:
        pyodbc_ok = False
    else:
        pyodbc_ok = True

    try:
        import keyring  # noqa: PLC0415, F401
    except ImportError:
        keyring_ok = False
    else:
        keyring_ok = True

    pip_row_ok = pyodbc_ok and keyring_ok
    missing = []
    if not pyodbc_ok:
        missing.append("pyodbc")
    if not keyring_ok:
        missing.append("keyring")
    rows.append(
        EnvironmentCheckRow(
            key="python_packages",
            label="Python packages (pyodbc, keyring)",
            ok=pip_row_ok,
            detail="Installed and importable."
            if pip_row_ok
            else f"Missing: {', '.join(missing)}. Use Install to download in the background.",
            fix=None if pip_row_ok else AutoFixKind.PIP_CORE,
        )
    )

    driver_ok = False
    if not pyodbc_ok:
        driver_detail = "Install the Python packages above first; then ODBC drivers can be listed."
        driver_fix = None
    else:
        assert pyodbc_mod is not None
        try:
            drivers = list(pyodbc_mod.drivers())
        except Exception as e:  # noqa: BLE001
            driver_detail = f"Could not list drivers: {e}"
            driver_fix = AutoFixKind.WINGET_ODBC
        else:
            if any(_SQL_SERVER_ODBC_RE.search(d) for d in drivers):
                driver_ok = True
                driver_detail = "A Microsoft «ODBC Driver … for SQL Server» is registered."
                driver_fix = None
            elif sys.platform == "win32":
                driver_detail = (
                    "No SQL Server ODBC driver found. Install will try winget (you may see a Windows permission prompt)."
                )
                driver_fix = AutoFixKind.WINGET_ODBC
            else:
                if drivers:
                    drv_part = ", ".join(drivers[:12]) + ("…" if len(drivers) > 12 else "")
                else:
                    drv_part = "(none)"
                driver_detail = (
                    "Windows-first app: no matching SQL Server ODBC driver. "
                    f"pyodbc sees: {drv_part}"
                )
                driver_fix = AutoFixKind.WINGET_ODBC

    rows.append(
        EnvironmentCheckRow(
            key="odbc_driver",
            label="Microsoft ODBC Driver for SQL Server",
            ok=driver_ok,
            detail=driver_detail,
            fix=driver_fix,
        )
    )

    return rows


def environment_ready(rows: list[EnvironmentCheckRow]) -> bool:
    return all(r.ok for r in rows)


# --- Legacy helpers (older dialog code paths) ---


@dataclass(frozen=True)
class PrerequisiteIssue:
    code: str
    title: str
    detail: str
    help_url: str | None = None


def gather_prerequisite_issues() -> list[PrerequisiteIssue]:
    """Backward-compatible flat issue list for simple consumers."""
    issues: list[PrerequisiteIssue] = []
    for row in evaluate_environment():
        if row.ok:
            continue
        code = row.key
        title = row.label
        detail = row.detail
        url = MS_ODBC_DOWNLOAD_URL if row.key == "odbc_driver" else None
        issues.append(PrerequisiteIssue(code=code, title=title, detail=detail, help_url=url))
    return issues
