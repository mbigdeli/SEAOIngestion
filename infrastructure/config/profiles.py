"""Connection profiles: non-secret fields on disk; password via keyring."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from infrastructure.config.paths import profiles_dir


@dataclass
class ConnectionProfile:
    profile_id: str
    server: str
    database: str
    username: str
    driver: str = "ODBC Driver 17 for SQL Server"
    encrypt: bool = True
    trust_server_certificate: bool = False
    connection_timeout_sec: int = 30

    def profile_path(self) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.profile_id)
        return profiles_dir() / f"{safe}.json"

    def save_public_fields(self) -> None:
        path = self.profile_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "profile_id": self.profile_id,
            "server": self.server,
            "database": self.database,
            "username": self.username,
            "driver": self.driver,
            "encrypt": self.encrypt,
            "trust_server_certificate": self.trust_server_certificate,
            "connection_timeout_sec": self.connection_timeout_sec,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_profile(profile_id: str) -> ConnectionProfile | None:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in profile_id)
    path = profiles_dir() / f"{safe}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return ConnectionProfile(
        profile_id=data.get("profile_id", profile_id),
        server=data["server"],
        database=data["database"],
        username=data["username"],
        driver=data.get("driver", "ODBC Driver 17 for SQL Server"),
        encrypt=bool(data.get("encrypt", True)),
        trust_server_certificate=bool(data.get("trust_server_certificate", False)),
        connection_timeout_sec=int(data.get("connection_timeout_sec", 30)),
    )


def list_profile_ids() -> list[str]:
    d = profiles_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.json"))
