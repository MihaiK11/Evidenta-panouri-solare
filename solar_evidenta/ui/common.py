"""Componente mici refolosite în toate tab-urile."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QMessageBox,
                               QTableWidgetItem, QWidget)

from ..config import MONTHS_RO


def fmt(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}".replace(",", " ")


def parse_num(text: str) -> float | None:
    text = (text or "").strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def qdate_to_date(q: QDate) -> date:
    return date(q.year(), q.month(), q.day())


def date_to_qdate(d: date) -> QDate:
    return QDate(d.year, d.month, d.day)


class NumField(QLineEdit):
    """Câmp numeric care acceptă și virgulă (2,56) și poate rămâne gol."""

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAlignment(Qt.AlignRight)
        self.textChanged.connect(self._validate)

    def _validate(self) -> None:
        bad = bool(self.text().strip()) and parse_num(self.text()) is None
        if self.property("invalid") != bad:
            self.setProperty("invalid", bad)
            self.style().unpolish(self)
            self.style().polish(self)

    def value(self) -> float | None:
        return parse_num(self.text())

    def setValue(self, value: float | None) -> None:
        if value is None:
            self.clear()
        else:
            # fără „:g”: acela păstrează doar 6 cifre (24907.782 devenea 24907.8)
            self.setText(f"{value:.5f}".rstrip("0").rstrip("."))


class YearCombo(QComboBox):
    """Listă derulantă cu anii: anii cu date + anul curent + următorul."""
    year_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(90)
        self.set_years([])
        self.currentIndexChanged.connect(lambda _: self.year_changed.emit(self.year()))

    def set_years(self, years: list[int]) -> None:
        current = self.year() if self.count() else date.today().year
        all_years = sorted(set(years) | {date.today().year, date.today().year + 1, current})
        self.blockSignals(True)
        self.clear()
        for y in reversed(all_years):
            self.addItem(str(y), y)
        self.setCurrentIndex(self.findData(current))
        self.blockSignals(False)

    def year(self) -> int:
        return int(self.currentData()) if self.currentData() is not None else date.today().year

    def set_year(self, year: int) -> None:
        if self.findData(year) < 0:
            self.set_years([self.itemData(i) for i in range(self.count())] + [year])
        self.setCurrentIndex(self.findData(year))


class MonthPicker(QWidget):
    """Lună + an (ambele liste derulante). Valoare: 'YYYY-MM'."""
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.month = QComboBox()
        self.month.addItems(MONTHS_RO)
        self.month.setMinimumWidth(120)
        self.year = YearCombo()
        self.month.setCurrentIndex(date.today().month - 1)
        lay.addWidget(self.month)
        lay.addWidget(self.year)
        self.month.currentIndexChanged.connect(lambda _: self.changed.emit(self.value()))
        self.year.year_changed.connect(lambda _: self.changed.emit(self.value()))

    def value(self) -> str:
        return f"{self.year.year():04d}-{self.month.currentIndex() + 1:02d}"

    def setValue(self, month: str) -> None:
        self.blockSignals(True)
        self.year.set_year(int(month[:4]))
        self.month.setCurrentIndex(int(month[5:7]) - 1)
        self.blockSignals(False)
        self.changed.emit(self.value())

    def set_years(self, years: list[int]) -> None:
        self.year.set_years(years)


def num_item(value: float | None, decimals: int = 2, editable: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(fmt(value, decimals) if value is not None else "")
    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


def text_item(text: str, editable: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


def confirm(parent, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes
