"""Punctul de pornire al aplicației."""
from __future__ import annotations

import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from .config import APP_NAME, APP_TITLE, db_path
from .db import Repository, connect


def show_unexpected_errors() -> None:
    """În .exe nu există consolă: fără asta, o eroare neprevăzută ar trece fără niciun mesaj."""
    log = db_path().parent / "erori.log"

    def hook(kind, exc, tb) -> None:
        sys.__excepthook__(kind, exc, tb) if sys.__stderr__ else None
        text = "".join(traceback.format_exception(kind, exc, tb))
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"--- {datetime.now():%d.%m.%Y %H:%M:%S}\n{text}\n")
        except OSError:
            pass
        if QApplication.instance() and threading.current_thread() is threading.main_thread():
            QMessageBox.critical(None, "Eroare neașteptată",
                                 f"Ceva nu a mers, iar ultima acțiune poate nu s-a salvat.\n\n{kind.__name__}: {exc}"
                                 f"\n\nDetaliile sunt în: {log}")
    sys.excepthook = hook


def main() -> int:
    QLocale.setDefault(QLocale(QLocale.Romanian, QLocale.Moldova))
    app = QApplication(sys.argv)
    show_unexpected_errors()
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
