"""Pick an installed Microsoft SQL Server ODBC driver name (pyodbc / Windows)."""

from __future__ import annotations

import re
from typing import NamedTuple

# Align with installer script and runtime_checks
_SQL_SERVER_ODBC_RE = re.compile(r"ODBC Driver .* for SQL Server", re.IGNORECASE)
_DRIVER_VER_RE = re.compile(r"ODBC\s+Driver\s+(\d+)\s+for\s+SQL\s+Server", re.IGNORECASE)


class OdbcDriverResolution(NamedTuple):
    driver_name: str | None
    explanation: str


def list_sql_server_odbc_drivers() -> list[str]:
    import pyodbc  # noqa: PLC0415

    return [d for d in pyodbc.drivers() if _SQL_SERVER_ODBC_RE.search(d)]


def _version_rank(driver_name: str) -> int:
    m = _DRIVER_VER_RE.search(driver_name)
    return int(m.group(1)) if m else 0


def resolve_sql_server_odbc_driver(saved_driver_name: str | None) -> OdbcDriverResolution:
    """
    Choose the driver string to pass to pyodbc.

    - If the saved profile name is still installed, keep it (stable for that machine).
    - Otherwise pick the highest numbered «ODBC Driver N for SQL Server» on the system.
    """
    installed = list_sql_server_odbc_drivers()
    if not installed:
        return OdbcDriverResolution(
            None,
            "No Microsoft «ODBC Driver … for SQL Server» was found. Install one from Microsoft, then reopen the app.",
        )

    saved = (saved_driver_name or "").strip()
    if saved and saved in installed:
        return OdbcDriverResolution(
            saved,
            "Driver from your profile is installed — this name will be used.",
        )

    best = max(installed, key=lambda d: (_version_rank(d), d))
    if saved:
        return OdbcDriverResolution(
            best,
            f"The profile listed «{saved}», which is not installed. Using «{best}» instead.",
        )
    return OdbcDriverResolution(
        best,
        f"Auto-selected newest installed driver: «{best}» (read-only; not editable to avoid typos).",
    )


def materialize_profile_with_resolved_driver(profile: "ConnectionProfile") -> "ConnectionProfile | None":
    """Return a copy of ``profile`` with ``driver`` set to a name that exists on this machine."""
    from infrastructure.config.profiles import ConnectionProfile

    res = resolve_sql_server_odbc_driver(profile.driver)
    if not res.driver_name:
        return None
    return ConnectionProfile(
        profile_id=profile.profile_id,
        server=profile.server,
        database=profile.database,
        username=profile.username,
        driver=res.driver_name,
        encrypt=profile.encrypt,
        trust_server_certificate=profile.trust_server_certificate,
        connection_timeout_sec=profile.connection_timeout_sec,
    )
