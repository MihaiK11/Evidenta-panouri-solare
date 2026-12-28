"""Producția pe mai multe zile, lipită dintr-un Excel."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDateEdit, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                               QPushButton, QTableWidget, QVBoxLayout)

from ...core.format import fmt, WEEKDAYS
from .. import theme
from ..widgets import date_to_qdate, num_item, parse_num, qdate_to_date, text_item


def parse_pasted(text: str) -> list[float | None]:
    """Celulele copiate din Excel, în ordine (rând cu rând). Celulă goală = zi sărită (None)."""
    cells: list[float | None] = []
    for line in text.replace("\r", "").split("\n"):
        for cell in line.split("\t"):
            cells.append(parse_num(cell) if cell.strip() else None)
    while cells and cells[-1] is None:   # Excel adaugă un rând gol la final
        cells.pop()
    while cells and cells[0] is None:
        cells.pop(0)
    return cells


class PasteDialog(QDialog):
    """Mai multe zile deodată: pași explicați + previzualizare înainte de salvare."""

    def __init__(self, repo, start: date, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.values: list[float | None] = []
        self.setWindowTitle("Adaugă mai multe zile din Excel")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        steps = QLabel(
            "<b>1.</b> În Excel, <b>selectează celulele cu producția</b> pe zile — o coloană "
            "(de ex. B2:B31) sau un rând — și apasă <b>Ctrl+C</b>.<br>"
            "<b>2.</b> Alege mai jos <b>ziua căreia îi corespunde prima celulă</b>.<br>"
            "<b>3.</b> Apasă <b>„Lipește din Excel”</b>. Verifică tabelul, apoi <b>Salvează</b>.<br>"
            f"<span style='color:{theme.c('muted')}'>O celulă goală înseamnă că ziua aceea e sărită "
            "(rămâne cum era).</span>")
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.RichText)
        lay.addWidget(steps)

        row = QHBoxLayout()
        row.addWidget(QLabel("Prima celulă este ziua:"))
        self.start = QDateEdit(date_to_qdate(start))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat("dddd, dd.MM.yyyy")
        self.start.dateChanged.connect(lambda _: self._preview())
        row.addWidget(self.start)
        row.addStretch()
        paste = QPushButton("📋  Lipește din Excel  (Ctrl+V)")
        paste.setProperty("primary", True)
        paste.setShortcut("Ctrl+V")
        paste.clicked.connect(self._paste)
        row.addWidget(paste)
        lay.addLayout(row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Ziua", "Valoare nouă (kWh)", "Ce se întâmplă"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        lay.addWidget(self.table, 1)
        self.summary = QLabel("Încă nu ai lipit nimic.")
        self.summary.setObjectName("Muted")
        lay.addWidget(self.summary)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton("Anulează")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Salvează")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(self.save_btn)
        lay.addLayout(btns)

    def _paste(self) -> None:
        values = parse_pasted(QGuiApplication.clipboard().text())
        if not any(v is not None for v in values):
            QMessageBox.information(self, "Lipește", "Nu am găsit numere în ce ai copiat. În Excel selectează "
                                                     "celulele cu kWh și apasă Ctrl+C, apoi încearcă din nou.")
            return
        if len(values) > 366:
            QMessageBox.warning(self, "Lipește", f"Ai copiat {len(values)} celule — prea multe. "
                                                 "Copiază cel mult un an.")
            return
        self.values = values
        self._preview()

    def _rows(self) -> list[tuple[date, float | None]]:
        start = qdate_to_date(self.start.date())
        return [(start + timedelta(days=i), v) for i, v in enumerate(self.values)]

    def _preview(self) -> None:
        rows = self._rows()
        if not rows:
            return
        existing = self.repo.production_between(rows[0][0], rows[-1][0])
        self.table.setRowCount(len(rows))
        new = replaced = skipped = 0
        for i, (d, v) in enumerate(rows):
            self.table.setItem(i, 0, text_item(f"{WEEKDAYS[d.weekday()][:3]}, {d:%d.%m.%Y}"))
            self.table.setItem(i, 1, num_item(v) if v is not None else text_item(""))
            old = existing.get(d)
            if v is None:
                what, color = "sărită (celulă goală)", "muted"
                skipped += 1
            elif old is None:
                what, color = "nouă", "ok_fg"
                new += 1
            elif abs(old[0] - v) < 0.005:
                what, color = "la fel ca acum", "muted"
            else:
                what, color = f"înlocuiește {fmt(old[0])} kWh", "warn_fg"
                replaced += 1
            item = text_item(what)
            item.setForeground(theme.qc(color))
            self.table.setItem(i, 2, item)
        total = sum(v for _, v in rows if v is not None)
        parts = [f"{len(rows)} zile: {rows[0][0]:%d.%m} – {rows[-1][0]:%d.%m.%Y}", f"total {fmt(total)} kWh",
                 f"{new} noi"]
        if replaced:
            parts.append(f"<span style='color:{theme.c('warn_fg')}'>{replaced} înlocuite</span>")
        if skipped:
            parts.append(f"{skipped} sărite")
        self.summary.setText(" • ".join(parts))
        self.save_btn.setEnabled(True)
        self.save_btn.setProperty("primary", True)
        self.save_btn.style().unpolish(self.save_btn)
        self.save_btn.style().polish(self.save_btn)
        self.save_btn.setText(f"Salvează {new + replaced} zile")

    def _save(self) -> None:
        rows = [(d, v) for d, v in self._rows() if v is not None]
        self.repo.upsert_production_many(rows, source="manual", overwrite_manual=True)
        self.accept()
