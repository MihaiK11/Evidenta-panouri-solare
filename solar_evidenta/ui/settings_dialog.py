"""Setări: cont Solarman, sold inițial, toleranțe pentru verificări."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QVBoxLayout)

from ..integrations import credentials
from ..integrations.solarman import DEFAULT_BASE_URL, SolarmanClient, SolarmanError
from .common import MonthPicker, NumField


def make_client(repo) -> SolarmanClient | None:
    app_id = repo.get_setting("solarman_app_id") or ""
    email = repo.get_setting("solarman_email") or ""
    secret = credentials.get_secret("solarman_app_secret")
    password = credentials.get_secret("solarman_password")
    if not all([app_id, email, secret, password]):
        return None
    return SolarmanClient(app_id, secret, email, password,
                          base_url=repo.get_setting("solarman_base_url") or DEFAULT_BASE_URL)


class SettingsDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Setări")
        self.resize(520, 480)
        lay = QVBoxLayout(self)

        sm = QGroupBox("Cont SOLARMAN Smart")
        f = QFormLayout(sm)
        info = QLabel("appId și appSecret se cer gratuit de la Solarman "
                      "(service@solarmanpv.com) — vezi README. Parola și appSecret "
                      "se păstrează în Windows Credential Manager, nu în fișiere.")
        info.setWordWrap(True)
        f.addRow(info)
        self.email = QLineEdit(repo.get_setting("solarman_email") or "")
        self.password = QLineEdit(credentials.get_secret("solarman_password"))
        self.password.setEchoMode(QLineEdit.Password)
        self.app_id = QLineEdit(repo.get_setting("solarman_app_id") or "")
        self.app_secret = QLineEdit(credentials.get_secret("solarman_app_secret"))
        self.app_secret.setEchoMode(QLineEdit.Password)
        self.base_url = QLineEdit(repo.get_setting("solarman_base_url") or DEFAULT_BASE_URL)
        f.addRow("E-mail cont:", self.email)
        f.addRow("Parolă cont:", self.password)
        f.addRow("appId:", self.app_id)
        f.addRow("appSecret:", self.app_secret)
        f.addRow("Server API:", self.base_url)
        st = QHBoxLayout()
        self.station = QComboBox()
        sid = repo.get_setting("solarman_station_id")
        if sid:
            self.station.addItem(repo.get_setting("solarman_station_name") or sid, int(sid))
        load = QPushButton("Încarcă centralele")
        load.clicked.connect(self._load_stations)
        st.addWidget(self.station, 1)
        st.addWidget(load)
        f.addRow("Centrală:", st)
        lay.addWidget(sm)

        bal = QGroupBox("Sold")
        bf = QFormLayout(bal)
        self.opening_balance = NumField("0")
        self.opening_balance.setValue(repo.get_float_setting("opening_balance", 0.0))
        self.opening_month = MonthPicker()
        if repo.get_setting("opening_month"):
            self.opening_month.setValue(repo.get_setting("opening_month"))
        bf.addRow("Sold la începutul lunii (lei):", self.opening_balance)
        bf.addRow("Luna de la care se calculează soldul:", self.opening_month)
        lay.addWidget(bal)

        tol = QGroupBox("Verificări")
        tf = QFormLayout(tol)
        self.tol_kwh = NumField()
        self.tol_kwh.setValue(repo.get_float_setting("tolerance_kwh", 2.0))
        self.tol_pct = NumField()
        self.tol_pct.setValue(repo.get_float_setting("tolerance_percent", 2.0))
        tf.addRow("Diferență acceptată (kWh):", self.tol_kwh)
        tf.addRow("sau (%), oricare e mai mare:", self.tol_pct)
        lay.addWidget(tol)

        upd = QGroupBox("Actualizări")
        uf = QFormLayout(upd)
        self.auto_update = QCheckBox("Verifică la pornire dacă e o versiune nouă")
        self.auto_update.setChecked(repo.get_setting("auto_update_check", "1") != "0")
        uf.addRow(self.auto_update)
        lay.addWidget(upd)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _client(self) -> SolarmanClient:
        return SolarmanClient(self.app_id.text(), self.app_secret.text(), self.email.text(),
                              self.password.text(), base_url=self.base_url.text())

    def _load_stations(self) -> None:
        try:
            stations = self._client().list_stations()
        except SolarmanError as exc:
            QMessageBox.warning(self, "Solarman", str(exc))
            return
        self.station.clear()
        for s in stations:
            label = s.name + (f" ({s.capacity_kwp} kWp)" if s.capacity_kwp else "")
            self.station.addItem(label, s.id)
        if not stations:
            QMessageBox.information(self, "Solarman", "Contul nu are nicio centrală.")

    def _save(self) -> None:
        r = self.repo
        r.set_setting("solarman_email", self.email.text().strip())
        r.set_setting("solarman_app_id", self.app_id.text().strip())
        r.set_setting("solarman_base_url", self.base_url.text().strip() or DEFAULT_BASE_URL)
        if self.station.currentData() is not None:
            r.set_setting("solarman_station_id", str(self.station.currentData()))
            r.set_setting("solarman_station_name", self.station.currentText())
        ok = credentials.set_secret("solarman_password", self.password.text()) and \
            credentials.set_secret("solarman_app_secret", self.app_secret.text())
        if not ok and (self.password.text() or self.app_secret.text()):
            QMessageBox.warning(self, "Setări", "Nu am putut salva parola în Credential Manager.")
        r.set_setting("opening_balance", str(self.opening_balance.value() or 0))
        r.set_setting("opening_month", self.opening_month.value())
        r.set_setting("tolerance_kwh", str(self.tol_kwh.value() or 2))
        r.set_setting("tolerance_percent", str(self.tol_pct.value() or 2))
        r.set_setting("auto_update_check", "1" if self.auto_update.isChecked() else "0")
        r.set_setting("skip_version", None)
        self.accept()
