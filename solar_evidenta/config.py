"""Căi și constante ale aplicației."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "SolarEvidenta"
APP_TITLE = "Evidență Panouri Solare"
CURRENCY = "lei"

MONTHS_RO = [
    "Ianuarie", "Februarie", "Martie", "Aprilie", "Mai", "Iunie",
    "Iulie", "August", "Septembrie", "Octombrie", "Noiembrie", "Decembrie",
]


def data_dir() -> Path:
    """Folderul cu datele utilizatorului (nu intră în git).

    Windows: %APPDATA%\\SolarEvidenta ; alte sisteme: ~/.local/share/SolarEvidenta
    """
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    """Baza de date; poate fi suprascrisă cu variabila SOLAR_EVIDENTA_DB."""
    override = os.environ.get("SOLAR_EVIDENTA_DB")
    return Path(override) if override else data_dir() / "date.db"
