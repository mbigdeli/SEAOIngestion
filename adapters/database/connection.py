"""SQL Server connections via pyodbc; no secrets in logs."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import pyodbc

from infrastructure.config.profiles import ConnectionProfile

log = logging.getLogger(__name__)


@dataclass
class ConnectionTestResult:
    ok: bool
    message: str


def build_connection_string(profile: ConnectionProfile, password: str) -> str:
    enc = "yes" if profile.encrypt else "no"
    tsc = "yes" if profile.trust_server_certificate else "no"
    return (
        f"DRIVER={{{profile.driver}}};"
        f"SERVER={profile.server};"
        f"DATABASE={profile.database};"
        f"UID={profile.username};"
        f"PWD={password};"
        f"Encrypt={enc};"
        f"TrustServerCertificate={tsc};"
        f"Connection Timeout={profile.connection_timeout_sec};"
    )


def connect(profile: ConnectionProfile, password: str) -> pyodbc.Connection:
    conn_str = build_connection_string(profile, password)
    return pyodbc.connect(conn_str)


def test_connection(profile: ConnectionProfile, password: str) -> ConnectionTestResult:
    try:
        conn = connect(profile, password)
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
        cur.close()
        conn.close()
        return ConnectionTestResult(True, "Connection successful.")
    except Exception as e:
        log.exception("Connection test failed")
        return ConnectionTestResult(False, f"Connection failed: {e}")
