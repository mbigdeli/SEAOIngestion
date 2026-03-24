"""Remember last successful DB profile id (credentials stay in profile JSON + keyring)."""

from __future__ import annotations

import json

from infrastructure.config.paths import session_prefs_path


def get_last_profile_id() -> str | None:
    path = session_prefs_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    pid = data.get("last_profile_id")
    if not pid or not isinstance(pid, str):
        return None
    s = pid.strip()
    return s or None


def set_last_profile_id(profile_id: str) -> None:
    path = session_prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"last_profile_id": profile_id.strip()}, indent=2),
        encoding="utf-8",
    )
