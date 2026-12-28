"""Ferestrele pentru datele aduse din Solarman.

* PeriodDialog — alegi ce perioadă să se aducă
* SyncDialog   — arată zi de zi ce a venit: fie ca raport (s-a salvat deja), fie ca
                 previzualizare (alegi ce se înlocuiește, apoi salvezi)
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QTableWidget, QVBoxLayout)

from ..integrations.solarman import SyncReport
from . import theme
from .common import date_to_qdate, fmt, num_item, qdate_to_date, text_item

SOURCE_TEXT = {"solarman": "Solarman", "manual": "scris de mână", "excel": "Excel", "csv": "CSV",
               "dark": "🌙 fără lumină"}
WEEKDAYS = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]


def days_text(n: int) -> str:
    if n == 1:
        return "1 zi"
    return f"{n} zile" if n % 100 < 20 and (n < 20 or n % 100 > 0) else f"{n} de zile"


class PeriodDialog(QDialog):
    def __init__(self, first_day: date | None, replace_all: bool = True, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Adu o perioadă din Solarman")
        self.resize(520, 270)
        today = date.today()
        self._presets = {"month": today.replace(day=1), "year": date(today.year, 1, 1),
                         "all": first_day or date(today.year, 1, 1)}
        lay = QVBoxLayout(self)
        intro = QLabel("Aduce producția pe zile și îți arată <b>ce e nou și ce diferă</b>. "
                       "Nimic nu se salvează până nu confirmi.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        self.preset = QComboBox()
        for label, key in (("Luna asta", "month"), ("Anul acesta", "year"),
                           (f"Tot istoricul (din {self._presets['all']:%d.%m.%Y})", "all"),
                           ("Aleg eu datele", "custom")):
            self.preset.addItem(label, key)
        self.start, self.end = QDateEdit(), QDateEdit(date_to_qdate(today))
        for w in (self.start, self.end):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy")
            w.setMaximumDate(date_to_qdate(today))
        form.addRow("Perioada:", self.preset)
        form.addRow("De la:", self.start)
        form.addRow("Până la:", self.end)
        lay.addLayout(form)
        self.replace_all = QCheckBox("Înlocuiește toate datele din perioada aleasă cu cele din Solarman")
        self.replace_all.setChecked(replace_all)
        self.replace_hint = QLabel()
        self.replace_hint.setObjectName("Muted")
        self.replace_hint.setWordWrap(True)
        self.replace_all.toggled.connect(self._hint)
        self._hint(replace_all)
        lay.addWidget(self.replace_all)
        lay.addWidget(self.replace_hint)
        lay.addStretch()
        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton("Renunță")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("⟳  Aduce datele")
        self.ok.setProperty("primary", True)
        self.ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self.preset.currentIndexChanged.connect(self._apply_preset)
        self.preset.setCurrentIndex(1)
        for w in (self.start, self.end):
            w.dateChanged.connect(self._validate)

    def _hint(self, on: bool) -> None:
        self.replace_hint.setText(
            "Se înlocuiesc și zilele din Excel, și cele scrise de mână." if on else
            "Se completează doar zilele lipsă. Cele care diferă le vezi și alegi tu dacă le înlocuiești.")

    def _apply_preset(self, _i: int) -> None:
        key = self.preset.currentData()
        custom = key == "custom"
        self.start.setEnabled(custom)
        self.end.setEnabled(custom)
        if not custom:
            self.start.setDate(date_to_qdate(self._presets[key]))
            self.end.setDate(date_to_qdate(date.today()))
        self._validate()

    def _validate(self, *_args) -> None:
        self.ok.setEnabled(self.start.date() <= self.end.date())

    def period(self) -> tuple[date, date]:
        return qdate_to_date(self.start.date()), qdate_to_date(self.end.date())


class SyncDialog(QDialog):
    """preview=False: raport după sincronizare. preview=True: alegi ce se salvează."""

    def __init__(self, report: SyncReport, preview: bool, parent=None, replace_all: bool = False):
        super().__init__(parent)
        self.report, self.preview = report, preview
        self.setWindowTitle("Verifică înainte de salvare" if preview else "Ce s-a adus din Solarman")
        self.resize(760, 600)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.head = QLabel()
        self.head.setTextFormat(Qt.RichText)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)

        self.take_changed = QCheckBox()
        self.take_manual = QCheckBox()
        self.take_zero = QCheckBox()
        n_changed, n_kept = len(report.of("changed")), len(report.of("kept"))
        self.take_changed.setText(f"Înlocuiește și cele {days_text(n_changed)} care diferă cu valoarea din Solarman")
        self.take_manual.setText(f"Înlocuiește și cele {days_text(n_kept)} scrise de mână")
        self.take_changed.setVisible(preview and n_changed > 0)
        self.take_manual.setVisible(preview and n_kept > 0)
        n_zero = len(report.of("zero"))
        self.take_zero.setText(f"Pune 0 și la cele {days_text(n_zero)} unde Solarman trimite 0, dar în aplicație "
                               "există o valoare")
        self.take_zero.setToolTip("De obicei înseamnă că panourile au produs, dar aplicația Solarman n-a primit "
                                  "datele (loggerul n-avea internet). De aceea nu e bifat singur.")
        self.take_zero.setVisible(preview and n_zero > 0)
        self.take_changed.setChecked(preview and replace_all)
        self.take_manual.setChecked(preview and replace_all)
        for cb in (self.take_changed, self.take_manual, self.take_zero):
            cb.toggled.connect(self._fill)
            lay.addWidget(cb)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Ziua", "Era în aplicație\n(kWh)", "De unde era",
                                              "Din Solarman\n(kWh)", "Ce se întâmplă" if preview else "Ce s-a întâmplat"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        lay.addWidget(self.table, 1)
        self.show_same = QCheckBox(f"Arată și cele {days_text(len(report.of('same')))} neschimbate")
        self.show_same.setVisible(bool(report.of("same")))
        self.show_same.toggled.connect(self._fill)
        lay.addWidget(self.show_same)

        btns = QHBoxLayout()
        btns.addStretch()
        self.save_btn = QPushButton()
        self.save_btn.setProperty("primary", True)
        if preview:
            cancel = QPushButton("Renunță")
            cancel.clicked.connect(self.reject)
            btns.addWidget(cancel)
        else:
            self.save_btn.setText("Am înțeles")
        self.save_btn.clicked.connect(self.accept)
        btns.addWidget(self.save_btn)
        lay.addLayout(btns)
        self._fill()

    def _statuses(self) -> set[str]:
        out = {"new", "dark"}
        if not self.preview or self.take_changed.isChecked():
            out.add("changed")
        if self.preview and self.take_manual.isChecked():
            out.add("kept")
        if self.preview and self.take_zero.isChecked():
            out.add("zero")
        return out

    def rows_to_save(self) -> list[tuple[date, float]]:
        ok = self._statuses()
        return [(c.day, c.new) for c in self.report.changes if c.status in ok]

    def _fill(self, *_args) -> None:
        r, taken, p = self.report, self._statuses(), self.preview
        shown = [c for c in r.changes if c.status != "same" or self.show_same.isChecked()]
        self.table.setRowCount(len(shown))
        for i, c in enumerate(shown):
            if c.status == "same":
                what, color = "neschimbată", "muted"
            elif c.status not in taken:
                what = "rămâne cea scrisă de mână" if c.old_source == "manual" else "rămâne cum era"
                color = "muted"
            elif c.status == "new":
                what, color = ("se adaugă" if p else "adăugată"), "ok_fg"
            else:
                what, color = ("se înlocuiește" if p else "înlocuită"), "warn_fg"
            if c.day == date.today():
                what += " (azi, până la ora asta)"
            self.table.setItem(i, 0, text_item(f"{c.day:%d.%m.%Y}, {WEEKDAYS[c.day.weekday()]}"))
            self.table.setItem(i, 1, num_item(c.old, 2))
            self.table.setItem(i, 2, text_item(SOURCE_TEXT.get(c.old_source, c.old_source or "lipsea")))
            self.table.setItem(i, 3, num_item(c.new, 2))
            item = text_item(what)
            item.setForeground(theme.qc(color))
            self.table.setItem(i, 4, item)

        rows = self.rows_to_save()
        muted, warn = theme.c("muted"), theme.c("warn_fg")
        lines = [f"<b>Perioada {r.start:%d.%m.%Y} – {r.end:%d.%m.%Y}</b> &nbsp;"
                 f"<span style='color:{muted}'>(producția pe zile din SOLARMAN Smart)</span>"]
        n_new, n_repl = len(r.of("new")), len(r.of("dark", "changed"))
        lines.append(f"🆕 {'De adăugat' if p else 'Adăugate'}: <b>{days_text(n_new)}</b>, "
                     f"{fmt(sum(c.new for c in r.of('new')), 1)} kWh")
        if n_repl:
            lines.append(f"🔁 {'Diferă de ce ai în aplicație' if p else 'Înlocuite cu valoarea mai nouă'}: "
                         f"<b>{days_text(n_repl)}</b>")
        if r.of("kept"):
            lines.append(f"✋ {'Scrise de mână, diferite' if p else 'Păstrate ca în aplicație'}: "
                         f"<b>{days_text(len(r.of('kept')))}</b>")
        lines.append(f"✓ Neschimbate: {days_text(len(r.of('same')))}")
        if r.of("zero"):
            lines.append(f"<span style='color:{warn}'>⚠ Solarman trimite 0, dar în aplicație există o valoare: "
                         f"<b>{days_text(len(r.of('zero')))}</b></span>")
        if r.missing:
            listed = ", ".join(f"{d:%d.%m}" for d in r.missing[:10]) + ("…" if len(r.missing) > 10 else "")
            lines.append(f"<span style='color:{warn}'>⚠ Solarman nu are date pentru "
                         f"{days_text(len(r.missing))}: {listed}</span>")
        if not r.changes:
            lines.append(f"<span style='color:{warn}'>Solarman nu a trimis nicio zi pentru perioada asta.</span>")
        self.head.setText("<br>".join(lines))
        if p:
            self.save_btn.setText(f"💾  Salvează {days_text(len(rows))}" if rows else "Nimic de salvat")
            self.save_btn.setEnabled(bool(rows))
