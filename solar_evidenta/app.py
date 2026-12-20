"""Punctul de pornire al aplicației."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .config import APP_NAME, APP_TITLE, db_path
from .db import Repository, connect


def main() -> int:
    QLocale.setDefault(QLocale(QLocale.Romanian, QLocale.Moldova))
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setStyle("Fusion")
    from .ui import theme
    # în .exe (PyInstaller) fișierele stau în sys._MEIPASS
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    icon = base / "assets" / "icon.ico"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    font = app.font()
    font.setPointSize(max(font.pointSize(), 10))
    app.setFont(font)

    from .ui.main_window import MainWindow

    repo = Repository(connect(db_path()))
    theme.apply(app, repo.get_setting("theme") or "auto")
    window = MainWindow(repo)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
