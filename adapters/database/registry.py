"""Read-only queries against business (legacy) tables — no app metadata tables."""

from __future__ import annotations

import pyodbc


def count_ocids_in_db(cursor: pyodbc.Cursor, ocids: list[str]) -> int:
    if not ocids:
        return 0
    placeholders = ",".join("?" * len(ocids))
    cursor.execute(
        f"SELECT COUNT(*) FROM dbo.releases WHERE ocid IN ({placeholders})",
        *ocids,
    )
    row = cursor.fetchone()
    return int(row[0]) if row else 0
