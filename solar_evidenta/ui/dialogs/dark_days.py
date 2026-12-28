"""Fereastra „Zile fără lumină”: toate zilele în care panourile n-au produs (aproape) nimic."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QVBoxLayout)

from ...config import MONTHS_RO
from ...core.darkdays import dark_days, DEFAULT_THRESHOLD
from ...core.format import days_text, fmt, WEEKDAYS
from .. import theme
from ..widgets import num_item, NumField, text_item
from .solarman import SOURCE_TEXT

KIND_TEXT = {"zero": "🌙 fără lumină", "low": "🌙 foarte puțină lumină", "missing": "lipsesc datele"}


def threshold_of(repo) -> float:
    return repo.get_float_setting("dark_threshold_kwh", DEFAULT_THRESHOLD)


class DarkDaysDialog(QDialog):
    day_chosen = Signal(object)      # date -> calendarul se mută pe ziua aceea
    threshold_changed = Signal()

    def __init__(self, repo, year: int, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Zile fără lumină")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Anul:"))
        self.year = QComboBox()
        self.year.addItem("Toți anii", None)
        for y in sorted(set(repo.years_with_data()) | {year}, reverse=True):
            self.year.addItem(str(y), y)
        self.year.setCurrentIndex(self.year.findData(year))
        self.year.currentIndexChanged.connect(self._fill)
        bar.addWidget(self.year)
        bar.addSpacing(16)
        bar.addWidget(QLabel("Socotesc „foarte puțină lumină” sub:"))
        self.threshold = NumField()
        self.threshold.setFixedWidth(70)
        self.threshold.setValue(threshold_of(repo))
        self.threshold.editingFinished.connect(self._save_threshold)
        bar.addWidget(self.threshold)
        bar.addWidget(QLabel("kWh pe zi"))
        bar.addStretch()
        lay.addLayout(bar)

        self.head = QLabel()
        self.head.setTextFormat(Qt.RichText)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Ziua", "Produs (kWh)", "Ce a fost", "De unde știm"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.cellDoubleClicked.connect(lambda *_: self._go())
        lay.addWidget(self.table, 1)
        self.show_missing = QCheckBox()
        self.show_missing.toggled.connect(self._fill)
        lay.addWidget(self.show_missing)
        btns = QHBoxLayout()
        btns.addStretch()
        go = QPushButton("📅  Arată ziua în calendar")
        go.clicked.connect(self._go)
        close = QPushButton("Închide")
        close.clicked.connect(self.accept)
        for b in (go, close):
            b.setAutoDefault(False)       # Enter în câmpul de prag nu închide fereastra
            btns.addWidget(b)
        lay.addLayout(btns)
        self._fill()

    def _save_threshold(self) -> None:
        v = self.threshold.value()
        if v is None or v < 0:
            self.threshold.setValue(threshold_of(self.repo))
        elif v != threshold_of(self.repo):
            self.repo.set_setting("dark_threshold_kwh", str(v))
            self._fill()
            self.threshold_changed.emit()

    def _fill(self, *_args) -> None:
        year, first = self.year.currentData(), self.repo.first_production_day()
        today = date.today()
        self.days = []
        if first:
            start = max(first, date(year, 1, 1)) if year else first
            end = min(today, date(year, 12, 31)) if year else today
            self.days = dark_days(self.repo.production_between(start, end), start, end, threshold_of(self.repo))
        count = {k: sum(d.kind == k for d in self.days) for k in KIND_TEXT}
        dark = [d for d in self.days if d.kind != "missing"]
        months: dict[tuple, int] = {}
        for d in dark:
            months[(d.day.year, d.day.month)] = months.get((d.day.year, d.day.month), 0) + 1
        per_month = " • ".join(f"{MONTHS_RO[m - 1]}{'' if year else f' {y}'}: <b>{n}</b>"
                               for (y, m), n in sorted(months.items()))
        text = (f"🌙 <b>{days_text(len(dark))}</b> {f'în {year}' if year else 'în toți anii'}: {count['zero']} cu 0 kWh și "
                f"{count['low']} cu mai puțin de {fmt(threshold_of(self.repo), 1)} kWh.")
        if per_month:
            text += f"<br><span style='color:{theme.c('muted')}'>{per_month}</span>"
        self.head.setText(text)
        self.show_missing.setText(f"Arată și zilele fără nicio dată ({count['missing']})")
        self.show_missing.setVisible(count["missing"] > 0)

        self.rows = [d for d in reversed(self.days) if d.kind != "missing" or self.show_missing.isChecked()]
        self.table.setRowCount(len(self.rows))
        for i, d in enumerate(self.rows):
            what = text_item(KIND_TEXT[d.kind])
            if d.kind == "missing":
                what.setForeground(theme.qc("warn_fg"))
            source = "marcată de tine" if d.source == "dark" else SOURCE_TEXT.get(d.source, d.source or "—")
            for c, item in enumerate([text_item(f"{d.day:%d.%m.%Y}, {WEEKDAYS[d.day.weekday()]}"),
                                      num_item(d.kwh, 2), what, text_item(source)]):
                self.table.setItem(i, c, item)

    def _go(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.rows):
            self.day_chosen.emit(self.rows[row].day)
            self.accept()
