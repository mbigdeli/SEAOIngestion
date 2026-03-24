"""OS credential store for SQL passwords (keyring / Windows Credential Manager)."""

from __future__ import annotations

import keyring

_SERVICE = "SEAO_Desktop_Ingestion_Manager"


def save_password(profile_id: str, password: str) -> None:
    keyring.set_password(_SERVICE, profile_id, password)


def get_password(profile_id: str) -> str | None:
    return keyring.get_password(_SERVICE, profile_id)


def delete_password(profile_id: str) -> None:
    try:
        keyring.delete_password(_SERVICE, profile_id)
    except keyring.errors.PasswordDeleteError:
        pass
