"""Fereastra principală: tab-uri, meniu, sincronizare în fundal."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QTabWidget

from .. import __version__
from ..config import APP_TITLE, db_path
from ..exporters.excel_report import export_report
from ..importers.csv_production import import_csv
from ..importers.excel_legacy import import_workbook
from ..integrations.solarman import SolarmanError, sync_production
from .invoices_tab import InvoicesTab
from . import theme
from .meter_tab import MeterTab
from .production_tab import ProductionTab
from .settings_dialog import SettingsDialog, make_client
from .summary_tab import SummaryTab


class SyncWorker(QObject):
    """Rulează sincronizarea Solarman pe alt fir, ca fereastra să nu înghețe."""
    finished = Signal(int)
    failed = Signal(str)

    def __init__(self, client, station_id: int):
        super().__init__()
        self.client, self.station_id = client, station_id

    def run(self) -> None:
        try:
            # conexiune SQLite separată: obiectele sqlite nu se pot folosi între fire
            from ..db import Repository, connect
            repo = Repository(connect(db_path()))
            self.finished.emit(sync_production(repo, self.client, self.station_id))
        except SolarmanError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Eroare neașteptată: {exc}")


class MainWindow(QMainWindow):
    def __init__(self, repo):
        super().__init__()
        self.repo = repo
        self.setWindowTitle(f"{APP_TITLE}  v{__version__}")
        self.resize(1180, 760)
        self._thread: QThread | None = None

        self.tabs = QTabWidget()
        self.summary = SummaryTab(repo)
        self.production = ProductionTab(repo)
        self.meter = MeterTab(repo)
        self.invoices = InvoicesTab(repo)
        self.tabs.addTab(self.summary, "📊  Sumar")
        self.tabs.addTab(self.meter, "🔢  Contor")
        self.tabs.addTab(self.invoices, "🧾  Facturi")
        self.tabs.addTab(self.production, "☀️  Producție")
        self.setCentralWidget(self.tabs)

        for tab in (self.production, self.meter, self.invoices):
            tab.data_changed.connect(self.refresh_all)
        self.production.sync_requested.connect(self.sync_solarman)
        self.tabs.currentChanged.connect(lambda _: self.refresh_current())

        self._menus()
        self.refresh_all()
        self.statusBar().showMessage(f"Baza de date: {db_path()}")

    def _menus(self) -> None:
        def act(menu, text, slot, shortcut=None):
            a = QAction(text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            menu.addAction(a)
            return a

        f = self.menuBar().addMenu("&Fișier")
        act(f, "Importă Excel-ul vechi…", self.import_excel)
        act(f, "Importă producție din CSV…", self.import_csv)
        act(f, "Exportă raport Excel…", self.export_excel, "Ctrl+E")
        f.addSeparator()
        act(f, "Copie de siguranță a bazei de date…", self.backup)
        f.addSeparator()
        act(f, "Ieșire", self.close, "Ctrl+Q")

        s = self.menuBar().addMenu("&Solarman")
        act(s, "Sincronizează acum", self.sync_solarman, "F5")
        act(s, "Setări…", self.open_settings, "Ctrl+,")

        v = self.menuBar().addMenu("&Aspect")
        group = QActionGroup(self)
        for key, label in [("auto", "Ca în Windows"), ("light", "Luminos"), ("dark", "Întunecat")]:
            a = act(v, label, lambda _=False, k=key: self.set_theme(k))
            a.setCheckable(True)
            a.setChecked(theme.mode() == key)
            group.addAction(a)

        h = self.menuBar().addMenu("&Ajutor")
        act(h, "Despre", lambda: QMessageBox.about(
            self, APP_TITLE,
            f"<b>{APP_TITLE}</b> v{__version__}<br>Evidența producției panourilor, "
            f"a contorului și a facturilor.<br><br>Date: {db_path()}"))

    def set_theme(self, key: str) -> None:
        self.repo.set_setting("theme", key)
        theme.apply(QApplication.instance(), key)
        self.refresh_all()

    # --- reîmprospătare ---------------------------------------------------
    def refresh_current(self) -> None:
        self.tabs.currentWidget().refresh()

    def refresh_all(self) -> None:
        for tab in (self.summary, self.production, self.meter, self.invoices):
            tab.refresh()

    # --- acțiuni ------------------------------------------------------------
    def open_settings(self) -> None:
        if SettingsDialog(self.repo, self).exec():
            self.refresh_all()

    def sync_solarman(self) -> None:
        if self._thread is not None:
            return
        client = make_client(self.repo)
        station = self.repo.get_setting("solarman_station_id")
        if client is None or not station:
            QMessageBox.information(self, "Solarman",
                                    "Completează întâi contul Solarman și alege centrala (Solarman → Setări).")
            self.open_settings()
            return
        self.statusBar().showMessage("Se aduc datele din Solarman…")
        self.production.sync_btn.setEnabled(False)
        self._thread = QThread(self)
        self._worker = SyncWorker(client, int(station))
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._sync_done)
        self._worker.failed.connect(self._sync_failed)
        self._thread.start()

    def _end_sync(self) -> None:
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self.production.sync_btn.setEnabled(True)

    def _sync_done(self, count: int) -> None:
        self._end_sync()
        self.repo.set_setting("solarman_last_sync", date.today().isoformat())
        self.statusBar().showMessage(f"Solarman: {count} zile actualizate.", 8000)
        self.refresh_all()

    def _sync_failed(self, message: str) -> None:
        self._end_sync()
        self.statusBar().clearMessage()
        QMessageBox.warning(self, "Solarman", message)

    def import_excel(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Excel-ul vechi", "", "Excel (*.xlsx *.xlsm)")
        if not path:
            return
        try:
            report = import_workbook(self.repo, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import", f"Nu am putut citi fișierul:\n{exc}")
            return
        QMessageBox.information(self, "Import Excel", report.text())
        self.refresh_all()

    def import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "CSV cu producția", "", "CSV (*.csv *.txt)")
        if path:
            n = import_csv(self.repo, path)
            QMessageBox.information(self, "Import CSV", f"{n} zile importate.")
            self.refresh_all()

    def export_excel(self) -> None:
        default = str(Path.home() / f"Evidenta solar {date.today():%Y-%m-%d}.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, "Salvează raportul", default, "Excel (*.xlsx)")
        if path:
            export_report(self.repo, path)
            self.statusBar().showMessage(f"Raport salvat: {path}", 8000)

    def backup(self) -> None:
        default = str(Path.home() / f"solar-backup-{date.today():%Y-%m-%d}.db")
        path, _ = QFileDialog.getSaveFileName(self, "Copie de siguranță", default, "Bază de date (*.db)")
        if path:
            import sqlite3
            dest = sqlite3.connect(path)
            self.repo.conn.backup(dest)
            dest.close()
            self.statusBar().showMessage(f"Copie salvată: {path}", 8000)
