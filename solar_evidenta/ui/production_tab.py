"""Tab „Producție”: zilele unei luni; se pot corecta direct în tabel."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QVBoxLayout, QWidget)

from ..core.calculations import month_bounds
from . import theme
from .common import MonthPicker, fmt, num_item, parse_num, text_item

SOURCES = {"solarman": "Solarman", "manual": "Manual", "excel": "Excel vechi", "csv": "CSV"}
WEEKDAYS = ["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"]


class ProductionTab(QWidget):
    sync_requested = Signal()
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self._loading = False
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Luna:"))
        self.picker = MonthPicker()
        self.picker.changed.connect(lambda _: self.refresh())
        top.addWidget(self.picker)
        top.addStretch()
        self.sync_btn = QPushButton("⟳  Aduce din Solarman")
        self.sync_btn.clicked.connect(self.sync_requested.emit)
        top.addWidget(self.sync_btn)
        root.addLayout(top)

        hint = QLabel("Poți scrie sau corecta valorile direct în coloana kWh. "
                      "Valorile corectate manual nu sunt suprascrise la sincronizare.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Ziua", "kWh", "Sursa"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.itemChanged.connect(self._on_edit)
        root.addWidget(self.table, 1)

        self.total = QLabel()
        self.total.setObjectName("Total")
        root.addWidget(self.total)

    def refresh(self) -> None:
        self._loading = True
        self.picker.set_years(self.repo.years_with_data())
        first, last = month_bounds(self.picker.value())
        data = self.repo.production_between(first, last)
        self.table.setRowCount(last.day)
        for i in range(last.day):
            d = date(first.year, first.month, i + 1)
            kwh, src = data.get(d, (None, ""))
            day = text_item(f"{d.day:02d}.{d.month:02d}.{d.year}  {WEEKDAYS[d.weekday()]}")
            day.setData(Qt.UserRole, d.isoformat())
            self.table.setItem(i, 0, day)
            item = num_item(kwh, editable=True)
            if src == "manual":
                item.setBackground(theme.qc("manual_bg"))
            self.table.setItem(i, 1, item)
            self.table.setItem(i, 2, text_item(SOURCES.get(src, src)))
        total = sum(v for v, _ in data.values())
        missing = sum(1 for i in range(last.day)
                      if date(first.year, first.month, i + 1) not in data
                      and date(first.year, first.month, i + 1) < date.today())
        self.total.setText(f"Total lună: {fmt(total)} kWh   •   zile cu date: {len(data)}/{last.day}"
                           + (f"   •   lipsesc {missing} zile trecute" if missing else ""))
        self._loading = False

    def _on_edit(self, item) -> None:
        if self._loading or item.column() != 1:
            return
        d = date.fromisoformat(self.table.item(item.row(), 0).data(Qt.UserRole))
        text = item.text().strip()
        if not text:
            self.repo.delete_production(d)
        else:
            value = parse_num(text)
            if value is None or value < 0:
                self.refresh()
                return
            self.repo.upsert_production(d, value, source="manual")
        self.refresh()
        self.data_changed.emit()
