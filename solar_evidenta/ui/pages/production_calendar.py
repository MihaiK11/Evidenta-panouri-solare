"""Calendarul lunii: cum se desenează o zi și tastele din tabel."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QStyle, QStyledItemDelegate, QTableWidget

from ...core.darkdays import classify
from ...core.format import fmt, fmt_exact
from .. import theme

ROLE_DATE = Qt.UserRole
ROLE_KWH = Qt.UserRole + 1
ROLE_SRC = Qt.UserRole + 2
ROLE_WEEK = Qt.UserRole + 3


class DayDelegate(QStyledItemDelegate):
    """Desenează o zi: numărul zilei sus-stânga, kWh mare la mijloc, fundal după valoare."""

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab

    def paint(self, painter: QPainter, option, index) -> None:
        iso = index.data(ROLE_DATE)
        painter.save()
        rect = option.rect.adjusted(2, 2, -2, -2)
        week = index.data(ROLE_WEEK)
        if week is not None:  # coloana „Total săpt.”
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.qc("header"))
            painter.drawRoundedRect(rect, 6, 6)
            f = QFont(option.font)
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(theme.qc("text") if week else theme.qc("muted"))
            painter.drawText(rect, Qt.AlignCenter, fmt(week, 1) if week else "—")
            painter.restore()
            return
        if not iso:  # celulă din afara lunii
            painter.fillRect(option.rect, theme.qc("window"))
            painter.restore()
            return
        d = date.fromisoformat(iso)
        kwh = index.data(ROLE_KWH)
        src = index.data(ROLE_SRC)

        # fundal
        bg = theme.qc("base")
        night = {"zero": "fără lumină", "low": "puțină lumină"}.get(classify(d, kwh, self.tab.dark_threshold))
        if night:
            bg = theme.qc("night_bg")
        elif kwh is not None and self.tab.max_kwh > 0:
            base = theme.qc("produced")
            strength = 0.12 + 0.55 * min(kwh / self.tab.max_kwh, 1.0)
            bg = QColor(base)
            bg.setAlphaF(strength)
        elif kwh is None and d < date.today():
            bg = theme.qc("warn_bg")
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.qc("base"))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 6, 6)

        # contur: selecție / azi
        if option.state & QStyle.State_Selected:
            painter.setPen(QPen(theme.qc("accent"), 2.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 6, 6)
        elif d == date.today():
            painter.setPen(QPen(theme.qc("accent"), 1.5, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 6, 6)

        # numărul zilei
        small = QFont(option.font)
        small.setPointSizeF(option.font.pointSizeF() * 0.85)
        painter.setFont(small)
        painter.setPen(theme.qc("muted"))
        painter.drawText(rect.adjusted(7, 4, -6, 0), Qt.AlignLeft | Qt.AlignTop, str(d.day))
        marks = " ".join(m for m, on in (("✎", src == "manual"), ("🌙", night)) if on)
        if marks:
            painter.drawText(rect.adjusted(6, 4, -7, 0), Qt.AlignRight | Qt.AlignTop, marks)

        # valoarea
        big = QFont(option.font)
        big.setPointSizeF(option.font.pointSizeF() * 1.25)
        big.setBold(True)
        painter.setFont(big)
        if night:
            painter.setPen(theme.qc("text"))
            value = "0" if kwh <= 0 else fmt(kwh)
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, value)
            if rect.height() >= 70:          # pe ferestre mici rămâne doar luna din colț
                painter.setFont(small)
                painter.setPen(theme.qc("muted"))
                painter.drawText(rect.adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, night)
        elif kwh is not None:
            painter.setPen(theme.qc("text"))
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, fmt(kwh))
        elif d < date.today():
            painter.setPen(theme.qc("warn_fg"))
            painter.setFont(small)
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, "lipsă")
        painter.restore()

    def createEditor(self, parent, option, index):
        if not index.data(ROLE_DATE):
            return None
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignCenter)
        editor.setPlaceholderText("kWh")
        return editor

    def setEditorData(self, editor, index) -> None:
        kwh = index.data(ROLE_KWH)
        # când se începe editarea tastând o cifră, Qt pune singur tasta în editor
        if not editor.text():
            editor.setText(fmt_exact(kwh) if kwh is not None else "")
            editor.selectAll()

    def setModelData(self, editor, model, index) -> None:
        self.tab.save_day(date.fromisoformat(index.data(ROLE_DATE)), editor.text())

    def updateEditorGeometry(self, editor, option, index) -> None:
        editor.setGeometry(option.rect.adjusted(6, 22, -6, -6))


class CalendarTable(QTableWidget):
    """Tabel 6×7 cu tastele: Delete șterge, Enter editează, săgețile navighează."""
    delete_pressed = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.state() != QAbstractItemView.EditingState:
            self.delete_pressed.emit()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.state() != QAbstractItemView.EditingState:
            self.edit(self.currentIndex())
            return
        super().keyPressEvent(event)
