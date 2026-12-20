"""Componente mici refolosite în toate tab-urile."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QMessageBox, QSpinBox,
                               QTableWidgetItem, QWidget)

from ..config import MONTHS_RO

WARN_BG = QColor("#FCE4E4")
OK_BG = QColor("#E8F5E9")
MANUAL_BG = QColor("#FFF8E1")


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
        self.setStyleSheet("background:#FCE4E4" if bad else "")

    def value(self) -> float | None:
        return parse_num(self.text())

    def setValue(self, value: float | None) -> None:
        if value is None:
            self.clear()
        else:
            self.setText(f"{value:g}" if abs(value) < 1e6 else f"{value:.2f}")


class MonthPicker(QWidget):
    """Lună + an, cu semnal la schimbare. Valoare: 'YYYY-MM'."""
    changed = Signal(str)

    def __init__(self, parent=None, with_month: bool = True):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.month = QComboBox()
        self.month.addItems(MONTHS_RO)
        self.year = QSpinBox()
        self.year.setRange(2015, 2100)
        today = date.today()
        self.year.setValue(today.year)
        self.month.setCurrentIndex(today.month - 1)
        if with_month:
            lay.addWidget(self.month)
        else:
            self.month.hide()
        lay.addWidget(self.year)
        self.month.currentIndexChanged.connect(lambda _: self.changed.emit(self.value()))
        self.year.valueChanged.connect(lambda _: self.changed.emit(self.value()))

    def value(self) -> str:
        return f"{self.year.value():04d}-{self.month.currentIndex() + 1:02d}"

    def setValue(self, month: str) -> None:
        self.year.setValue(int(month[:4]))
        self.month.setCurrentIndex(int(month[5:7]) - 1)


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
