"""Rândul de butoane cu care se alege luna sau trimestrul: Tot anul | Ian … Dec | Trim. I … IV."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QWidget

from ...config import MONTHS_RO

ROMAN = ["I", "II", "III", "IV"]


def period_month_numbers(key: str) -> list[int]:
    """year -> 1..12, q2 -> 4..6, m05 -> 5"""
    if key == "year":
        return list(range(1, 13))
    if key.startswith("q"):
        q = int(key[1])
        return list(range(3 * q - 2, 3 * q + 1))
    return [int(key[1:])]


def period_name(key: str) -> str:
    if key == "year":
        return "anul"
    return f"trimestrul {ROMAN[int(key[1]) - 1]}" if key[0] == "q" else MONTHS_RO[int(key[1:]) - 1].lower()


class PeriodStrip(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.key = "year"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, text, stretch in ([("year", "Tot anul", 3)]
                                   + [(f"m{i:02d}", m[:3], 2) for i, m in enumerate(MONTHS_RO, start=1)]
                                   + [(f"q{i}", f"Trim. {r}", 3) for i, r in enumerate(ROMAN, start=1)]):
            if key in ("m01", "q1"):
                lay.addSpacing(10)
            b = QPushButton(text)
            b.setCheckable(True)
            b.setProperty("segment", True)
            b.setProperty("compact", True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(text) + 12)      # să încapă toate pe un laptop
            b.clicked.connect(lambda _=False, k=key: self.choose("year" if k == self.key else k))
            group.addButton(b)
            lay.addWidget(b, stretch)
            self.buttons[key] = b
        self.buttons["year"].setChecked(True)

    def choose(self, key: str) -> None:
        self.key = key
        self.buttons[key].setChecked(True)
        self.changed.emit()

    def set_available(self, months: set[int]) -> None:
        """Lunile fără nicio dată nu se pot apăsa. Dacă tocmai aceea era aleasă, revine la tot anul."""
        for key, b in self.buttons.items():
            ready = key == "year" or bool(months & set(period_month_numbers(key)))
            b.setEnabled(ready)
            name = period_name(key)
            b.setToolTip("" if key == "year" else f"Arată doar {name}. Încă un click = tot anul." if ready
                         else f"Nu sunt date pentru {name}")
            if key == self.key and not ready:
                self.key = "year"
                self.buttons["year"].setChecked(True)
