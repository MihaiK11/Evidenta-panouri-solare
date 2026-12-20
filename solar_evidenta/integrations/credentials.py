"""Secretele (parola Solarman, appSecret) stau în Windows Credential Manager,
nu în baza de date și niciodată în git."""
from __future__ import annotations

SERVICE = "SolarEvidenta"

try:
    import keyring
    from keyring.errors import KeyringError
except ImportError:  # pragma: no cover
    keyring = None
    KeyringError = Exception


def get_secret(name: str) -> str:
    if keyring is None:
        return ""
    try:
        return keyring.get_password(SERVICE, name) or ""
    except KeyringError:
        return ""


def set_secret(name: str, value: str) -> bool:
    if keyring is None:
        return False
    try:
        if value:
            keyring.set_password(SERVICE, name, value)
        else:
            try:
                keyring.delete_password(SERVICE, name)
            except KeyringError:
                pass
        return True
    except KeyringError:
        return False
