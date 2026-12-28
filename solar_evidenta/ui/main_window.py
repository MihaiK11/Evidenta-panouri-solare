"""Fereastra principală: paginile din meniul din stânga, meniul de sus, sincronizare, actualizări."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QProgressDialog, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, updater
from ..config import APP_TITLE, db_path
from ..core.calculations import month_bounds
from ..core.format import days_text
from ..exporters.excel_report import export_month, export_report, export_year
from ..importers.csv_production import import_csv
from ..importers.excel_legacy import import_workbook
from . import theme
from .dialogs.settings import make_client, SettingsDialog
from .dialogs.solarman import PeriodDialog, SyncDialog
from .pages.invoices import InvoicesTab
from .pages.meter import MeterTab
from .pages.money import MoneyTab
from .pages.payback import PaybackTab
from .pages.production import ProductionTab
from .pages.summary import SummaryTab
from .widgets import MonthPicker, YearCombo
from .workers import SyncWorker, UpdateWorker


class MainWindow(QMainWindow):
    def __init__(self, repo):
        super().__init__()
        self.repo = repo
        self.setWindowTitle(f"{APP_TITLE}  v{__version__}")
        self._thread: QThread | None = None

        self.summary = SummaryTab(repo)
        self.money = MoneyTab(repo)
        self.payback = PaybackTab(repo)
        self.invoices = InvoicesTab(repo)
        self.meter = MeterTab(repo)
        self.production = ProductionTab(repo)
        self.pages = QStackedWidget()
        self.nav: dict[str, QPushButton] = {}
        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._build_nav())
        lay.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        self.nav["summary"].setChecked(True)

        for tab in (self.production, self.meter, self.invoices):
            tab.data_changed.connect(self.refresh_all)
        self.production.sync_requested.connect(self.sync_solarman)
        self.production.period_requested.connect(self.sync_period)
        self.summary.navigate.connect(self._open_todo)
        self.summary.open_meter.connect(lambda: self.go_to("meter"))

        self._menus()
        self.refresh_all()
        # bara de jos apare doar când are ceva de spus
        self.statusBar().messageChanged.connect(lambda text: self.statusBar().setVisible(bool(text)))
        self.statusBar().hide()
        self._restore_size()
        self._upd_thread: QThread | None = None
        self._upd_silent = True
        if self.repo.get_setting("auto_update_check", "1") != "0":
            QTimer.singleShot(4000, lambda: self.check_updates(silent=True))

    # --- meniul din stânga ----------------------------------------------------------
    NAV = [("REZULTATE", [("summary", "Sumar"), ("money", "Venit și cheltuieli"), ("payback", "Amortizare")]),
           ("DATE INTRODUSE", [("invoices", "Facturi"), ("meter", "Contor"), ("production", "Producție")])]
    ICONS = {"summary": "📊", "money": "💵", "payback": "💰", "invoices": "🧾", "meter": "🔢", "production": "☀️"}

    def _build_nav(self) -> QFrame:
        nav = QFrame()
        nav.setObjectName("Nav")
        nav.setFixedWidth(182)
        lay = QVBoxLayout(nav)
        lay.setContentsMargins(8, 4, 8, 8)
        lay.setSpacing(2)
        group = QButtonGroup(self)
        number = 0
        for title, items in self.NAV:
            label = QLabel(title)
            label.setObjectName("NavGroup")
            lay.addWidget(label)
            for key, name in items:
                number += 1
                b = QPushButton(f"{self.ICONS[key]}  {name}")
                b.setObjectName("NavItem")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.setShortcut(f"Ctrl+{number}")
                b.setToolTip(f"Ctrl+{number}")
                b.clicked.connect(lambda _=False, k=key: self.go_to(k))
                group.addButton(b)
                lay.addWidget(b)
                self.nav[key] = b
                self.pages.addWidget(getattr(self, key))
        lay.addStretch()
        for i in range(self.pages.count()):
            self.pages.widget(i).layout().setContentsMargins(16, 12, 16, 12)
        return nav

    def go_to(self, key: str) -> None:
        self.nav[key].setChecked(True)
        self.nav[key].setFocus()
        self.pages.setCurrentWidget(getattr(self, key))
        self.refresh_current()

    def _open_todo(self, item) -> None:
        self.go_to(item.page)
        if item.page == "invoices" and item.month:
            self.invoices.open_month(item.month)

    def _restore_size(self) -> None:
        """Mărimea de data trecută; prima dată, cât încape pe ecran."""
        saved = self.repo.get_setting("window_geometry")
        if saved and self.restoreGeometry(QByteArray.fromBase64(saved.encode())):
            return
        screen = self.screen().availableGeometry()
        self.resize(min(1360, screen.width() - 40), min(860, screen.height() - 60))

    def closeEvent(self, event) -> None:
        self.repo.set_setting("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        super().closeEvent(event)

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
        ex = f.addMenu("Exportă în Excel")
        act(ex, "Tot (toți anii)…", self.export_excel, "Ctrl+E")
        act(ex, "Un an…", self.export_year)
        act(ex, "O lună…", self.export_month)
        f.addSeparator()
        act(f, "Copie de siguranță a bazei de date…", self.backup)
        f.addSeparator()
        act(f, "Ieșire", self.close, "Ctrl+Q")

        s = self.menuBar().addMenu("&Solarman")
        act(s, "Sincronizează acum (zilele noi)", self.sync_solarman, "F5")
        act(s, "Adu o perioadă…", self.sync_period)
        act(s, "Setări…", self.open_settings, "Ctrl+,")

        v = self.menuBar().addMenu("&Aspect")
        group = QActionGroup(self)
        for key, label in [("auto", "Ca în Windows"), ("light", "Luminos"), ("dark", "Întunecat")]:
            a = act(v, label, lambda _=False, k=key: self.set_theme(k))
            a.setCheckable(True)
            a.setChecked(theme.mode() == key)
            group.addAction(a)

        h = self.menuBar().addMenu("&Ajutor")
        act(h, "Verifică actualizări…", lambda: self.check_updates(silent=False))
        act(h, "Despre", lambda: QMessageBox.about(
            self, APP_TITLE,
            f"<b>{APP_TITLE}</b> v{__version__}<br>Evidența producției panourilor, "
            f"a contorului și a facturilor.<br><br>Date: {db_path()}"))

    # --- actualizări -------------------------------------------------------------
    # ATENȚIE: semnalele din UpdateWorker se leagă doar de metode ale ferestrei, nu de
    # lambda / funcții interne. O lambda rulează pe firul worker-ului, iar ferestrele
    # deschise de acolo nu apar pe ecran (așa nu mergea actualizarea în 0.4.0 și 0.5.0).
    def _run_in_thread(self, worker: UpdateWorker, method) -> None:
        self._upd_thread = QThread(self)
        self._upd_worker = worker
        worker.moveToThread(self._upd_thread)
        self._upd_thread.started.connect(method)
        self._upd_thread.start()

    def _stop_thread(self) -> None:
        if self._upd_thread:
            self._upd_thread.quit()
            self._upd_thread.wait()
            self._upd_thread = None

    def check_updates(self, silent: bool) -> None:
        if self._upd_thread is not None:
            # verificarea de la pornire încă rulează: răspunsul ei va fi arătat
            self._upd_silent = self._upd_silent and silent
            return
        self._upd_silent = silent
        repo_name = self.repo.get_setting("update_repo") or updater.DEFAULT_REPO
        worker = UpdateWorker(repo_name)
        worker.found.connect(self._update_found, Qt.QueuedConnection)
        worker.failed.connect(self._update_failed, Qt.QueuedConnection)
        if not silent:
            self.statusBar().showMessage("Caut o versiune nouă…")
        self._run_in_thread(worker, worker.check)

    def _update_failed(self, message: str) -> None:
        silent = self._upd_silent
        self._stop_thread()
        self.statusBar().clearMessage()
        if not silent:  # la pornire nu deranjăm pe nimeni dacă nu e internet
            QMessageBox.warning(self, "Actualizări", message)

    def _update_found(self, info) -> None:
        silent = self._upd_silent
        self._stop_thread()
        self.statusBar().clearMessage()
        if not updater.is_newer(info.version):
            if not silent:
                QMessageBox.information(self, "Actualizări",
                                        f"Ai ultima versiune ({__version__}).")
            return
        if silent and self.repo.get_setting("skip_version") == info.version:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Versiune nouă")
        box.setIcon(QMessageBox.Information)
        box.setText(f"<b>Versiunea {info.version} e disponibilă.</b><br>Acum ai {__version__}.")
        notes = info.notes[:600] + ("…" if len(info.notes) > 600 else "")
        notes_html = ("<br><br><b>Ce e nou:</b><br>" + notes.replace("\n", "<br>")) if notes else ""
        box.setInformativeText("Datele tale rămân neatinse la actualizare." + notes_html)
        if updater.can_self_update() and info.asset_url:
            update_btn = box.addButton("Actualizează acum", QMessageBox.AcceptRole)
        else:
            update_btn = box.addButton("Deschide pagina de descărcare", QMessageBox.AcceptRole)
        box.addButton("Mai târziu", QMessageBox.RejectRole)
        skip_btn = box.addButton("Sari peste versiunea asta", QMessageBox.DestructiveRole) if silent else None
        box.exec()
        clicked = box.clickedButton()
        if skip_btn is not None and clicked is skip_btn:
            self.repo.set_setting("skip_version", info.version)
        elif clicked is update_btn:
            if updater.can_self_update() and info.asset_url:
                self._download_update(info)
            else:
                QDesktopServices.openUrl(QUrl(info.page_url))

    def _download_update(self, info) -> None:
        self._dl_dialog = QProgressDialog(f"Se descarcă versiunea {info.version}…", None, 0, 100, self)
        self._dl_dialog.setWindowTitle("Actualizare")
        self._dl_dialog.setMinimumDuration(0)
        self._dl_dialog.setAutoClose(False)
        self._dl_dialog.setAutoReset(False)
        self._dl_dialog.show()
        worker = UpdateWorker(self.repo.get_setting("update_repo") or updater.DEFAULT_REPO, info)
        worker.progress.connect(self._download_progress, Qt.QueuedConnection)
        worker.downloaded.connect(self._download_done, Qt.QueuedConnection)
        worker.failed.connect(self._download_failed, Qt.QueuedConnection)
        self._run_in_thread(worker, worker.download)

    def _download_progress(self, got: int, total: int) -> None:
        self._dl_dialog.setValue(int(got * 100 / total) if total else 0)

    def _download_done(self, path: str) -> None:
        self._stop_thread()
        self._dl_dialog.close()
        QMessageBox.information(self, "Actualizare",
                                "Descărcat. Aplicația se închide, se actualizează și pornește din nou.")
        try:
            updater.run_installer(path)
        except OSError as exc:      # ex. blocat de Windows / antivirus
            QMessageBox.warning(self, "Actualizare",
                                f"Nu am putut porni installer-ul:\n{exc}\n\nÎl poți porni manual: {path}")
            return
        QApplication.instance().quit()

    def _download_failed(self, message: str) -> None:
        self._stop_thread()
        self._dl_dialog.close()
        QMessageBox.warning(self, "Actualizare", message)

    def set_theme(self, key: str) -> None:
        self.repo.set_setting("theme", key)
        theme.apply(QApplication.instance(), key)
        self.refresh_all()

    # --- reîmprospătare ---------------------------------------------------
    def refresh_current(self) -> None:
        self.pages.currentWidget().refresh()

    def refresh_all(self) -> None:
        for tab in (self.summary, self.money, self.production, self.meter, self.invoices, self.payback):
            tab.refresh()

    # --- acțiuni ------------------------------------------------------------
    def open_settings(self) -> None:
        if SettingsDialog(self.repo, self).exec():
            self.refresh_all()

    def sync_solarman(self) -> None:
        self._start_sync(None)

    def sync_period(self) -> None:
        if self._thread is not None or not self._solarman_ready():
            return
        # tot istoricul: de la prima factură sau citire, nu doar de la prima zi cu producție
        starts = [month_bounds(i.month)[0] for i in self.repo.invoices()[:1]] \
            + [r.read_on for r in self.repo.readings()[:1]] + [d for d in [self.repo.first_production_day()] if d]
        dlg = PeriodDialog(min(starts, default=None),
                           self.repo.get_setting("solarman_replace_all", "1") != "0", self)
        if dlg.exec():
            self.repo.set_setting("solarman_replace_all", "1" if dlg.replace_all.isChecked() else "0")
            self._start_sync(dlg.period())

    def _solarman_ready(self) -> bool:
        if make_client(self.repo) is not None and self.repo.get_setting("solarman_station_id"):
            return True
        QMessageBox.information(self, "Solarman",
                                "Completează întâi contul Solarman și alege centrala (Solarman → Setări).")
        self.open_settings()
        return False

    def _start_sync(self, period) -> None:
        if self._thread is not None or not self._solarman_ready():
            return
        self._sync_dialog = QProgressDialog("Se aduc datele din Solarman…", None, 0, 0, self)
        self._sync_dialog.setWindowTitle("Solarman")
        self._sync_dialog.setMinimumDuration(400)
        self._sync_dialog.setAutoClose(False)
        self._sync_dialog.setAutoReset(False)
        self.production.sync_btn.setEnabled(False)
        self.production.period_btn.setEnabled(False)
        self._thread = QThread(self)
        self._worker = SyncWorker(make_client(self.repo), int(self.repo.get_setting("solarman_station_id")), period)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._sync_progress, Qt.QueuedConnection)
        self._worker.finished.connect(self._sync_done, Qt.QueuedConnection)
        self._worker.failed.connect(self._sync_failed, Qt.QueuedConnection)
        self._thread.start()

    def _sync_progress(self, done: int, total: int) -> None:
        self._sync_dialog.setMaximum(total)
        self._sync_dialog.setValue(done)
        self._sync_dialog.setLabelText(f"Se aduc datele din Solarman… luna {done} din {total}")

    def _end_sync(self) -> None:
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self._sync_dialog.close()
        self.production.sync_btn.setEnabled(True)
        self.production.period_btn.setEnabled(True)

    def _sync_done(self, report) -> None:
        preview = self._worker.period is not None
        self._end_sync()
        dlg = SyncDialog(report, preview, self,
                         replace_all=self.repo.get_setting("solarman_replace_all", "1") != "0")
        if preview:
            if not dlg.exec():
                self.statusBar().showMessage("Solarman: nu s-a salvat nimic.", 8000)
                return
            rows = dlg.rows_to_save()
            self.repo.upsert_production_many(rows, source="solarman", overwrite_manual=True)
            added = len(report.of("new"))
            replaced = len(rows) - added
        else:
            added, replaced = len(report.of("new")), len(report.of("dark", "changed"))
        parts = []
        if added:
            parts.append(f"{days_text(added)} {'nouă' if added == 1 else 'noi'}")
        if replaced:
            parts.append(f"{days_text(replaced)} {'înlocuită' if replaced == 1 else 'înlocuite'}")
        info = ", ".join(parts) or "nimic nou"
        self.repo.set_setting("solarman_last_sync", date.today().isoformat())
        self.repo.set_setting("solarman_last_sync_info", info)
        self.statusBar().showMessage(f"Solarman: {info}.", 15000)
        self.refresh_all()
        if not preview:
            dlg.exec()

    def _sync_failed(self, message: str) -> None:
        self._end_sync()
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

    def _ask_period(self, title: str, widget) -> bool:
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        form = QFormLayout(dlg)
        form.addRow("Alege:", widget)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Exportă")
        buttons.button(QDialogButtonBox.Cancel).setText("Renunță")
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        return dlg.exec() == QDialog.Accepted

    def _save_path(self, name: str) -> str | None:
        path, _ = QFileDialog.getSaveFileName(self, "Salvează raportul", str(Path.home() / f"{name}.xlsx"),
                                              "Excel (*.xlsx)")
        return path or None

    def export_year(self) -> None:
        combo = YearCombo()
        combo.set_years(self.repo.years_with_data())
        combo.set_year(date.today().year)
        if self._ask_period("Export pe un an", combo):
            path = self._save_path(f"Evidenta solar {combo.year()}")
            if path:
                export_year(self.repo, path, combo.year())
                self.statusBar().showMessage(f"Raport salvat: {path}", 8000)

    def export_month(self) -> None:
        picker = MonthPicker()
        picker.set_years(self.repo.years_with_data())
        y, m = date.today().year, date.today().month - 1
        picker.setValue(f"{y - (m == 0):04d}-{(m - 1) % 12 + 1:02d}")   # luna trecută
        if self._ask_period("Export pe o lună", picker):
            month = picker.value()
            path = self._save_path(f"Evidenta solar {month}")
            if path:
                export_month(self.repo, path, month)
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
