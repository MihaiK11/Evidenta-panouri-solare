"""Componente mici refolosite în toate tab-urile."""
from __future__ import annotations

import math
import re
from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QScrollArea,
                               QSizePolicy, QTableWidgetItem, QVBoxLayout, QWidget)

from ..config import MONTHS_RO
from ..core.format import fmt, fmt_exact, NBSP
from . import theme


def parse_num(text: str) -> float | None:
    """„4,99”, „4.99”, „1 583,40”, „1.583,40”, „1230,55 lei” -> număr; None dacă nu e număr."""
    text = re.sub(r"\s", "", text or "").replace("−", "-")
    text = re.sub(r"(lei|kwh)$", "", text, flags=re.IGNORECASE)
    if "," in text and "." in text:       # ultimul semn e zecimala, celălalt desparte miile
        thousands = "." if text.rfind(",") > text.rfind(".") else ","
        text = text.replace(thousands, "")
    elif text.count(".") > 1 or text.count(",") > 1:
        text = text.replace(".", "").replace(",", "")
    text = text.replace(",", ".")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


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
        self.mark(self.is_invalid())

    def is_invalid(self) -> bool:
        return bool(self.text().strip()) and parse_num(self.text()) is None

    def mark(self, bad: bool) -> None:
        """Chenar roșu (și pentru un câmp gol care trebuie completat)."""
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
            self.setText(fmt_exact(value).replace(NBSP, "").replace("−", "-"))      # toate zecimalele, cu virgulă


class _NoWheelCombo(QComboBox):
    """Rotița mouse-ului derulează pagina, nu schimbă pe nesimțite luna sau anul."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class YearCombo(_NoWheelCombo):
    """Anii cu date + anul curent + următorul. Cu editable=True se poate și scrie orice an."""
    year_changed = Signal(int)

    def __init__(self, parent=None, editable: bool = False, all_label: str | None = None):
        super().__init__(parent)
        self.all_label = all_label          # dacă e dat, prima opțiune = toți anii, iar year() întoarce 0
        self.setMinimumWidth(90)
        if editable:
            self.setEditable(True)
            self.setInsertPolicy(QComboBox.NoInsert)
            self.setCompleter(None)
            self.lineEdit().setMaxLength(4)
            self.lineEdit().editingFinished.connect(self._typed)
            self.setToolTip("Alege din listă sau scrie anul (ex. 2024) și apasă Enter")
        self.set_years([])
        self.currentIndexChanged.connect(lambda _: self.year_changed.emit(self.year()))

    def set_years(self, years: list[int]) -> None:
        current = self.year() if self.count() else date.today().year
        all_years = sorted(y for y in set(years) | {date.today().year, date.today().year + 1, current} if y)
        self.blockSignals(True)
        self.clear()
        if self.all_label:
            self.addItem(self.all_label, 0)
        for y in reversed(all_years):
            self.addItem(str(y), y)
        self.setCurrentIndex(self.findData(current))
        self.blockSignals(False)

    def year(self) -> int:
        return int(self.currentData()) if self.currentData() is not None else date.today().year

    def _typed(self) -> None:
        text = self.lineEdit().text().strip()
        year = int(text) if text.isdigit() else 0
        if 0 < year < 100:
            year += 2000
        if 2000 <= year <= 2100 and year != self.year():
            self.set_year(year)
        self.lineEdit().setText(str(self.year()))     # an greșit -> rămâne cel dinainte

    def set_year(self, year: int) -> None:
        if self.findData(year) < 0:
            self.set_years([self.itemData(i) for i in range(self.count())] + [year])
        self.setCurrentIndex(self.findData(year))


class MonthPicker(QWidget):
    """Lună (listă) + an (listă sau scris de mână). Valoare: 'YYYY-MM'."""
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.month = _NoWheelCombo()
        self.month.addItems(MONTHS_RO)
        self.month.setMinimumWidth(120)
        self.year = YearCombo(editable=True)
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


class Card(QFrame):
    def __init__(self, title: str, color_key: str | None = None):
        super().__init__()
        self.setObjectName("Card")
        self.color_key = color_key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("CardTitle")
        self.value = QLabel("—")
        self.value.setObjectName("CardValue")
        self.sub = QLabel("")
        self.sub.setObjectName("CardSub")
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, value: str, sub: str = "", sub_color: str | None = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        self.sub.setStyleSheet(f"color:{theme.c(sub_color)}" if sub_color else "")
        if self.color_key:
            self.setStyleSheet(f"QFrame#Card {{ border-left: 4px solid {theme.c(self.color_key)}; }}")


class PageHeader(QWidget):
    """Antetul fiecărei pagini: titlu, o propoziție despre ce faci aici și butoanele principale."""

    def __init__(self, title: str, subtitle: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        name = QLabel(title)
        name.setObjectName("PageTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        sub.setContentsMargins(4, 5, 0, 0)
        lay.addWidget(name)
        lay.addWidget(sub, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)


def set_banner(label: QLabel, text: str, color_key: str) -> None:
    """Banda colorată care spune în ce stare e formularul."""
    label.setText(text)
    label.setStyleSheet(f"background:{theme.c('header')}; border-left:4px solid {theme.c(color_key)}; "
                        "border-radius:4px; padding:7px 10px;")


def scrollable(widget: QWidget) -> QScrollArea:
    """Pe ecrane mici partea asta se derulează, în loc să forțeze fereastra mai mare decât ecranul."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(widget)
    area.viewport().setAutoFillBackground(False)
    widget.setAutoFillBackground(False)
    area.setMinimumWidth(min(widget.minimumSizeHint().width() + 14, 460))      # să nu iasă tăiat pe lățime
    return area
