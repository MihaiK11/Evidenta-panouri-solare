"""Tab „Contor”: aici se notează cifrele citite o dată pe lună.

Din ele aplicația calculează cât s-a consumat / vândut / produs în fiecare lună
și le compară cu factura și cu aplicația Solarman.

* sus: ce e tab-ul + când a fost ultima citire
* mijloc: câte un card pentru fiecare cifră de citit (contor electric / aplicație)
* jos: rezultatul pe luni, alături de factură; citirile brute sunt la „Toate citirile”
"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSplitter, QTableWidget, QVBoxLayout, QWidget)

from ..config import MONTHS_RO
from ..core.calculations import month_key, summarize_from_repo
from ..models import MeterReading
from . import theme
from .common import NumField, confirm, date_to_qdate, fmt, num_item, qdate_to_date, text_item

KINDS = {
    "import": "Consum din rețea",
    "export": "Injectat în rețea",
    "production": "Producție panouri",
    "other": "Altceva",
}
ICONS = {"import": "⬇", "export": "⬆", "production": "☀", "other": "•"}
HELP = {
    "import": "Pe ecranul contorului: codul 1.8.0 (A+).\nEnergia luată din rețea.",
    "export": "Pe ecranul contorului: codul 2.8.0 (A−).\nEnergia dată în rețea.",
    "production": "Din aplicația Solarman: producția totală\n(„Total”), nu cea de azi.",
    "other": "",
}
SOURCE = {"production": "Din aplicația Solarman"}


class RegisterCard(QFrame):
    """Un card pentru o cifră de citit: ultima valoare, câmpul nou, diferența."""

    def __init__(self, reg, last: MeterReading | None, when_getter):
        super().__init__()
        self.reg, self.last, self.when_getter = reg, last, when_getter
        self.setObjectName("Card")
        self.setStyleSheet(f"QFrame#Card {{ border-top: 3px solid {theme.c(self._color())}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(4)
        title = QLabel(f"{ICONS.get(reg.kind, '•')}  {reg.name}")
        f = QFont(title.font())
        f.setBold(True)
        f.setPointSize(f.pointSize() + 1)
        title.setFont(f)
        lay.addWidget(title)
        src = QLabel(SOURCE.get(reg.kind, "De pe contorul electric"))
        src.setObjectName("CardSub")
        lay.addWidget(src)
        if HELP.get(reg.kind):
            hl = QLabel(HELP[reg.kind])
            hl.setObjectName("Muted")
            hl.setWordWrap(True)
            lay.addWidget(hl)
        lay.addSpacing(4)
        self.last_label = QLabel(f"Ultima citire: <b>{fmt(last.value, 0)}</b> pe {last.read_on:%d.%m.%Y}"
                                 if last else "Nicio citire încă")
        lay.addWidget(self.last_label)
        self.field = NumField("scrie cifra de acum")
        big = QFont(self.field.font())
        big.setPointSize(big.pointSize() + 4)
        self.field.setFont(big)
        self.field.setMinimumHeight(38)
        self.field.textChanged.connect(self.update_diff)
        lay.addWidget(self.field)
        self.diff = QLabel(" ")
        self.diff.setWordWrap(True)
        lay.addWidget(self.diff)
        lay.addStretch()

    def _color(self) -> str:
        return {"import": "consumed", "export": "injected", "production": "produced"}.get(self.reg.kind, "accent")

    def update_diff(self) -> None:
        v = self.field.value()
        if v is None or self.last is None:
            self.diff.setText(" ")
            return
        delta = v - self.last.value
        days = (self.when_getter() - self.last.read_on).days
        if delta < 0:
            self.diff.setText("⚠ Mai mic decât ultima citire — verifică cifra")
            self.diff.setStyleSheet(f"color:{theme.c('warn_fg')}")
        else:
            per_day = f", adică {fmt(delta / days, 1)} kWh/zi" if days > 0 else ""
            self.diff.setText(f"= <b>+{fmt(delta, 0)} kWh</b> în {days} zile{per_day}")
            self.diff.setStyleSheet(f"color:{theme.c('ok_fg')}")


class MeterTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.cards: list[RegisterCard] = []
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- ce e aici + starea citirilor
        intro = QFrame()
        intro.setObjectName("Card")
        il = QHBoxLayout(intro)
        il.setContentsMargins(16, 10, 16, 10)
        text = QLabel(
            "<b>Ce e aici:</b> o dată pe lună (ideal pe 1) notezi cifrele de pe contorul electric "
            "și producția totală din aplicația Solarman. Din diferența dintre două citiri aplicația află "
            "<b>cât s-a consumat, vândut și produs</b> în lună și <b>verifică factura</b>.")
        text.setWordWrap(True)
        il.addWidget(text, 1)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        il.addWidget(self.status)
        root.addWidget(intro)

        split = QSplitter(Qt.Vertical)

        # --- citire nouă
        entry = QWidget()
        el = QVBoxLayout(entry)
        el.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        h = QLabel("Citire nouă")
        hf = QFont(h.font())
        hf.setBold(True)
        hf.setPointSize(hf.pointSize() + 2)
        h.setFont(hf)
        bar.addWidget(h)
        bar.addSpacing(16)
        bar.addWidget(QLabel("din data:"))
        self.date = QDateEdit(date_to_qdate(date.today()))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        self.date.dateChanged.connect(lambda _: [c.update_diff() for c in self.cards])
        bar.addWidget(self.date)
        bar.addStretch()
        reg_btn = QPushButton("⚙  Ce se citește…")
        reg_btn.setToolTip("Adaugă, redenumește sau ascunde cifrele de citit")
        reg_btn.clicked.connect(self._edit_registers)
        bar.addWidget(reg_btn)
        el.addLayout(bar)
        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(10)
        el.addLayout(self.cards_row)
        save_row = QHBoxLayout()
        self.note = QLineEdit()
        self.note.setPlaceholderText("Notă (opțional), de ex. „citit de mama la 9:00”")
        save_row.addWidget(self.note, 1)
        save = QPushButton("💾  Salvează citirile")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        save_row.addWidget(save)
        el.addLayout(save_row)
        split.addWidget(entry)

        # --- rezultat pe luni
        hist = QWidget()
        hl = QVBoxLayout(hist)
        hl.setContentsMargins(0, 0, 0, 0)
        hbar = QHBoxLayout()
        h2 = QLabel("Pe luni: ce arată contorul față de factură și aplicație")
        h2.setFont(hf)
        hbar.addWidget(h2)
        hbar.addStretch()
        self.raw_btn = QPushButton("Toate citirile (corectare / ștergere)…")
        self.raw_btn.clicked.connect(self._show_raw)
        hbar.addWidget(self.raw_btn)
        hl.addLayout(hbar)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Luna",
            "⬇ Consum\ncontor (kWh)", "⬇ Consum\nfactură (kWh)",
            "⬆ Vândut\ncontor (kWh)", "⬆ Vândut\nfactură (kWh)",
            "☀ Producție\ncontor aplicație", "☀ Producție\nsuma zilelor",
        ])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setAlternatingRowColors(True)
        hl.addWidget(self.table, 1)
        legend = QLabel("Fiecare cifră = diferența dintre citirea de la începutul lunii și cea de la "
                        "începutul lunii următoare. Portocaliu = contorul și factura (sau aplicația) "
                        "nu se potrivesc — ține mouse-ul pe celulă.")
        legend.setObjectName("Muted")
        legend.setWordWrap(True)
        hl.addWidget(legend)
        split.addWidget(hist)
        split.setSizes([290, 460])
        root.addWidget(split, 1)

    # --- carduri -----------------------------------------------------------
    def _build_cards(self) -> None:
        while self.cards_row.count():
            w = self.cards_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cards = []
        regs = sorted(self.repo.registers(only_active=True), key=lambda r: (r.kind == "production", r.sort))
        for reg in regs:
            card = RegisterCard(reg, self.repo.last_reading(reg.id),
                                lambda: qdate_to_date(self.date.date()))
            self.cards_row.addWidget(card, 1)
            self.cards.append(card)

    def _save(self) -> None:
        when = qdate_to_date(self.date.date())
        to_save = [(c.reg, c.field.value()) for c in self.cards if c.field.value() is not None]
        if not to_save:
            QMessageBox.information(self, "Contor", "Scrie cel puțin o cifră într-unul din carduri.")
            return
        for reg, value in to_save:
            last = self.repo.last_reading(reg.id)
            if last and last.read_on < when and value < last.value:
                if not confirm(self, "Verifică cifra",
                               f"„{reg.name}”: {value:g} e mai mic decât citirea din "
                               f"{last.read_on:%d.%m.%Y} ({last.value:g}). Salvez totuși?"):
                    return
        for reg, value in to_save:
            self.repo.save_reading(MeterReading(reg.id, when, value, self.note.text().strip() or None))
        self.note.clear()
        self.refresh()
        self.data_changed.emit()

    # --- stare + tabel pe luni ---------------------------------------------
    def refresh(self) -> None:
        self._build_cards()
        readings = self.repo.readings()
        if readings:
            last = max(r.read_on for r in readings)
            days = (date.today() - last).days
            nxt = date(last.year + (last.month == 12), last.month % 12 + 1, 1)
            late = date.today() > nxt + timedelta(days=5)
            color = theme.c("warn_fg" if late else "muted")
            self.status.setText(f"Ultima citire: <b>{last:%d.%m.%Y}</b> (acum {days} zile)<br>"
                                f"<span style='color:{color}'>Următoarea: {nxt:%d.%m.%Y}"
                                f"{' — întârziată' if late else ''}</span>")
        else:
            self.status.setText("Încă nu ai nicio citire.")
        self._fill_months(readings)

    def _fill_months(self, readings) -> None:
        if not readings:
            self.table.setRowCount(0)
            return
        first = min(r.read_on for r in readings)
        months, cur = [], date(first.year, first.month, 1)
        today = date.today()
        while cur <= today:
            months.append(month_key(cur))
            cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        rows = [s for s in summarize_from_repo(self.repo, months) if s.meter_deltas or s.invoice]
        rows.reverse()
        self.table.setRowCount(len(rows))
        pairs = [("import", "consumed", "Contor (consum)", "Factură"),
                 ("export", "injected", "Contor (injectat)", "Factură"),
                 ("production", "produced", "Aplicație (contor total)", "Aplicație (suma zilelor)")]
        for r, s in enumerate(rows):
            self.table.setItem(r, 0, text_item(f"{MONTHS_RO[s.month_no - 1]} {s.year}"))
            for i, (kind, key, a, b) in enumerate(pairs):
                vals = s.sources.get(key, {})
                for j, label in enumerate((a, b)):
                    item = num_item(vals.get(label), 0)
                    if key in s.mismatches and label in vals:
                        item.setBackground(theme.qc("diff_bg"))
                        item.setToolTip(s.mismatches[key].replace(" • ", "\n"))
                    elif len(vals) >= 2 and label in vals:
                        item.setForeground(theme.qc("ok_fg"))
                        item.setToolTip("Se potrivește ✓")
                    self.table.setItem(r, 1 + 2 * i + j, item)

    # --- citiri brute -------------------------------------------------------------
    def _show_raw(self) -> None:
        RawReadingsDialog(self.repo, self).exec()
        self.refresh()
        self.data_changed.emit()

    def _edit_registers(self) -> None:
        if RegistersDialog(self.repo, self).exec():
            self.refresh()
            self.data_changed.emit()


class RawReadingsDialog(QDialog):
    """Toate citirile, cele mai noi sus; se pot șterge."""

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Toate citirile")
        self.resize(720, 520)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Data", "Ce s-a citit", "Cifra", "Față de citirea anterioară", "Notă"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        row.addStretch()
        delete = QPushButton("Șterge citirea selectată")
        delete.clicked.connect(self._delete)
        close = QPushButton("Închide")
        close.clicked.connect(self.accept)
        row.addWidget(delete)
        row.addWidget(close)
        lay.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        regs = {r.id: r for r in self.repo.registers()}
        prev: dict[int, MeterReading] = {}
        rows = []
        for r in self.repo.readings():
            p = prev.get(r.register_id)
            rows.append((r, r.value - p.value if p else None))
            prev[r.register_id] = r
        rows.reverse()
        self.table.setRowCount(len(rows))
        for i, (r, delta) in enumerate(rows):
            d = text_item(f"{r.read_on:%d.%m.%Y}")
            d.setData(Qt.UserRole, r.id)
            self.table.setItem(i, 0, d)
            self.table.setItem(i, 1, text_item(regs[r.register_id].name if r.register_id in regs else "?"))
            self.table.setItem(i, 2, num_item(r.value, 0))
            self.table.setItem(i, 3, num_item(delta, 0))
            self.table.setItem(i, 4, text_item(r.note or ""))

    def _delete(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        if confirm(self, "Șterge", "Ștergi citirea selectată?"):
            self.repo.delete_reading(self.table.item(row, 0).data(Qt.UserRole))
            self._fill()


class RegistersDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Ce se citește")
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
