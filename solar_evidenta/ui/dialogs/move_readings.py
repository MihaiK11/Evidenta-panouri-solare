"""Alegi care citiri din „Producție totală (aplicație)” sunt, de fapt, ale contorului (2.8.0)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QVBoxLayout)

from ...core.format import fmt_exact
from ...core.move_readings import Candidate
from .. import theme
from ..widgets import num_item, text_item


class MoveReadingsDialog(QDialog):
    def __init__(self, items: list[Candidate], parent=None):
        super().__init__(parent)
        self.items = sorted(items, key=lambda c: c.reading.read_on, reverse=True)
        self.setWindowTitle("Mută citiri la contor (2.8.0)")
        self.resize(900, 600)
        lay = QVBoxLayout(self)
        text = QLabel("În Excel, coloana „energie produsă aplicație” a fost completată o vreme cu cifrele de pe "
                      "<b>contor (2.8.0)</b>, nu cu producția. Bifează rândurile care sunt de pe contor; se mută doar "
                      "cele bifate. Ce pare sigur e deja bifat, dar verifică.")
        text.setWordWrap(True)
        lay.addWidget(text)
        t = self.table = QTableWidget(len(self.items), 6)
        t.setHorizontalHeaderLabels(["Data citirii", "Cifra", "A crescut\ncu (kWh)", "Produs de\npanouri (kWh)",
                                     "Vândut pe\nact (kWh)", "De ce"])
        t.verticalHeader().hide()
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSelectionMode(QTableWidget.NoSelection)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        for r, c in enumerate(self.items):
            day = text_item(f"{c.reading.read_on:%d.%m.%Y}")
            day.setFlags(day.flags() | Qt.ItemIsUserCheckable)
            day.setCheckState(Qt.Checked if c.suggested else Qt.Unchecked)
            value = text_item(fmt_exact(c.reading.value))
            value.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            why = text_item(c.why)
            why.setForeground(theme.qc("ok_fg" if c.suggested else "warn_fg"))
            for col, item in enumerate([day, value, num_item(c.grew, 0), num_item(c.produced, 0),
                                        num_item(c.act_kwh, 0), why]):
                t.setItem(r, col, item)
        t.itemChanged.connect(self._count)
        lay.addWidget(t, 1)
        buttons = QDialogButtonBox()
        self.ok = buttons.addButton("", QDialogButtonBox.AcceptRole)
        self.ok.setProperty("primary", True)
        buttons.addButton(QPushButton("Renunță"), QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._count()

    def selected_ids(self) -> list[int]:
        return [c.reading.id for r, c in enumerate(self.items) if self.table.item(r, 0).checkState() == Qt.Checked]

    def _count(self, *_args) -> None:
        n = len(self.selected_ids())
        self.ok.setText(f"Mută {n} citiri" if n != 1 else "Mută o citire")
        self.ok.setEnabled(n > 0)
