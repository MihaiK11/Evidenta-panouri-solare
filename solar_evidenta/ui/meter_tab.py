"""Tab „Contor”: introducere rapidă a citirilor + istoric.

Registrele (ce se citește de pe contor) se pot adăuga oricând din „Registre…”.
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
                               QVBoxLayout, QWidget)

from ..models import MeterReading
from . import theme
from .common import (NumField, confirm, date_to_qdate, fmt, num_item, qdate_to_date,
                     text_item)

KINDS = {
    "import": "Consum din rețea",
    "export": "Injectat în rețea",
    "production": "Producție panouri",
    "other": "Altceva",
}


class MeterTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        root = QVBoxLayout(self)

        self.form_box = QGroupBox("Citire nouă")
        form_root = QVBoxLayout(self.form_box)
        line = QHBoxLayout()
        line.addWidget(QLabel("Data citirii:"))
        self.date = QDateEdit(date_to_qdate(date.today()))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        line.addWidget(self.date)
        line.addStretch()
        reg_btn = QPushButton("Registre…")
        reg_btn.setToolTip("Adaugă sau redenumește ce se citește de pe contor")
        reg_btn.clicked.connect(self._edit_registers)
        line.addWidget(reg_btn)
        form_root.addLayout(line)

        self.grid = QGridLayout()
        form_root.addLayout(self.grid)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Notă (opțional)")
        form_root.addWidget(self.note)
        save = QPushButton("💾  Salvează citirea")
        save.setProperty("primary", True)
        save.setDefault(True)
        save.clicked.connect(self._save)
        form_root.addWidget(save, alignment=Qt.AlignRight)
        root.addWidget(self.form_box)

        hist = QGroupBox("Istoric citiri")
        hl = QVBoxLayout(hist)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Data", "Registru", "Index", "Diferență", "Notă"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hl.addWidget(self.table)
        delete = QPushButton("Șterge citirea selectată")
        delete.clicked.connect(self._delete)
        hl.addWidget(delete, alignment=Qt.AlignRight)
        root.addWidget(hist, 1)

        self.fields: dict[int, tuple[NumField, QLabel]] = {}

    # --- formular -------------------------------------------------------
    def _build_form(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.fields.clear()
        for row, reg in enumerate(self.repo.registers(only_active=True)):
            last = self.repo.last_reading(reg.id)
            field = NumField(f"ultima: {fmt(last.value, 1)} ({last.read_on:%d.%m.%Y})" if last else "index")
            diff = QLabel("")
            diff.setMinimumWidth(160)
            field.textChanged.connect(lambda _t, f=field, d=diff, prev=last: self._show_diff(f, d, prev))
            self.grid.addWidget(QLabel(f"{reg.name}:"), row, 0)
            self.grid.addWidget(field, row, 1)
            self.grid.addWidget(diff, row, 2)
            self.fields[reg.id] = (field, diff)

    @staticmethod
    def _show_diff(field: NumField, label: QLabel, prev: MeterReading | None) -> None:
        v = field.value()
        if v is None or prev is None:
            label.setText("")
            return
        delta = v - prev.value
        label.setText(f"+{fmt(delta, 1)} față de ultima" if delta >= 0 else "⚠ mai mic decât ultima citire")
        label.setStyleSheet(f"color:{theme.c('warn_fg') if delta < 0 else theme.c('ok_fg')}")

    def _save(self) -> None:
        when = qdate_to_date(self.date.date())
        to_save = [(rid, f.value()) for rid, (f, _) in self.fields.items() if f.value() is not None]
        if not to_save:
            QMessageBox.information(self, "Contor", "Completează cel puțin un index.")
            return
        for rid, value in to_save:
            last = self.repo.last_reading(rid)
            if last and last.read_on < when and value < last.value:
                if not confirm(self, "Verifică indexul",
                               f"Indexul {value:g} e mai mic decât citirea din "
                               f"{last.read_on:%d.%m.%Y} ({last.value:g}). Salvez totuși?"):
                    return
        for rid, value in to_save:
            self.repo.save_reading(MeterReading(rid, when, value, self.note.text().strip() or None))
        self.note.clear()
        self.refresh()
        self.data_changed.emit()

    # --- istoric --------------------------------------------------------
    def refresh(self) -> None:
        self._build_form()
        regs = {r.id: r for r in self.repo.registers()}
        readings = self.repo.readings()
        prev_by_reg: dict[int, MeterReading] = {}
        rows = []
        for r in readings:
            prev = prev_by_reg.get(r.register_id)
            rows.append((r, r.value - prev.value if prev else None))
            prev_by_reg[r.register_id] = r
        rows.reverse()  # cele mai noi sus
        self.table.setRowCount(len(rows))
        for i, (r, delta) in enumerate(rows):
            d = text_item(f"{r.read_on:%d.%m.%Y}")
            d.setData(Qt.UserRole, r.id)
            self.table.setItem(i, 0, d)
            self.table.setItem(i, 1, text_item(regs[r.register_id].name if r.register_id in regs else "?"))
            self.table.setItem(i, 2, num_item(r.value, 1))
            self.table.setItem(i, 3, num_item(delta, 1))
            self.table.setItem(i, 4, text_item(r.note or ""))

    def _delete(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        rid = self.table.item(row, 0).data(Qt.UserRole)
        if confirm(self, "Șterge", "Ștergi citirea selectată?"):
            self.repo.delete_reading(rid)
            self.refresh()
            self.data_changed.emit()

    def _edit_registers(self) -> None:
        if RegistersDialog(self.repo, self).exec():
            self.refresh()
            self.data_changed.emit()


class RegistersDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Registre contor")
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Tipul spune aplicației cum să folosească registrul în calcule "
                             "și în verificarea facturii."))
        self.rows: list[tuple] = []
        self.grid = QGridLayout()
        for c, h in enumerate(["Nume", "Tip", "Activ"]):
            self.grid.addWidget(QLabel(f"<b>{h}</b>"), 0, c)
        for reg in repo.registers():
            self._add_row(reg)
        lay.addLayout(self.grid)

        add_box = QGroupBox("Registru nou")
        form = QFormLayout(add_box)
        self.new_name = QLineEdit()
        self.new_kind = QComboBox()
        for k, v in KINDS.items():
            self.new_kind.addItem(v, k)
        add_btn = QPushButton("Adaugă")
        add_btn.clicked.connect(self._add)
        form.addRow("Nume:", self.new_name)
        form.addRow("Tip:", self.new_kind)
        form.addRow("", add_btn)
        lay.addWidget(add_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _add_row(self, reg) -> None:
        r = len(self.rows) + 1
        name = QLineEdit(reg.name)
        kind = QComboBox()
        for k, v in KINDS.items():
            kind.addItem(v, k)
        kind.setCurrentIndex(list(KINDS).index(reg.kind))
        active = QCheckBox()
        active.setChecked(reg.active)
        self.grid.addWidget(name, r, 0)
        self.grid.addWidget(kind, r, 1)
        self.grid.addWidget(active, r, 2)
        self.rows.append((reg, name, kind, active))

    def _add(self) -> None:
        name = self.new_name.text().strip()
        if not name:
            return
        rid = self.repo.add_register(name, self.new_kind.currentData())
        self._add_row(next(r for r in self.repo.registers() if r.id == rid))
        self.new_name.clear()

    def _save(self) -> None:
        for reg, name, kind, active in self.rows:
            reg.name = name.text().strip() or reg.name
            reg.kind = kind.currentData()
            reg.active = active.isChecked()
            self.repo.update_register(reg)
        self.accept()
