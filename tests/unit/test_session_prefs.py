from pathlib import Path

from infrastructure.config import session_prefs


def test_last_profile_roundtrip(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(session_prefs, "session_prefs_path", lambda: tmp_path / "session.json")
    assert session_prefs.get_last_profile_id() is None
    session_prefs.set_last_profile_id("prod-db")
    assert session_prefs.get_last_profile_id() == "prod-db"
