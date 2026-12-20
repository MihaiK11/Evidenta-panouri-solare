"""Tab „Facturi”: chitanța lunară de la furnizor + verificare față de contor și aplicație."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSplitter, QVBoxLayout, QWidget)

from ..config import MONTHS_RO
from ..core.calculations import Tolerance, month_bounds, previous_month, summarize
from ..models import Invoice
from . import theme
from .common import MonthPicker, NumField, confirm, fmt

FIELDS = [
    ("index_start", "Index început (kWh)"),
    ("index_end", "Index sfârșit (kWh)"),
    ("buy_price", "Preț consum (lei/kWh)"),
    ("injected_kwh", "Injectat achitat (kWh)"),
    ("sell_price", "Preț injectare (lei/kWh)"),
    ("injected_lei", "Primit pt. injectare (lei)"),
    ("retained_kwh", "Reținut de furnizor (kWh)"),
    ("retained_lei", "Reținut de furnizor (lei)"),
    ("compensation_lei", "Compensație de la stat (lei)"),
    ("adjustment_lei", "Alte corecții sold (lei)"),
]


def month_label(month: str) -> str:
    return f"{MONTHS_RO[int(month[5:7]) - 1]} {month[:4]}"


class InvoicesTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        root = QHBoxLayout(self)
        split = QSplitter()
        root.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        new_btn = QPushButton("＋  Factură nouă")
        new_btn.clicked.connect(self.new_invoice)
        ll.addWidget(new_btn)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._select)
        ll.addWidget(self.list)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        box = QGroupBox("Factură / chitanță")
        form = QFormLayout(box)
        self.month = MonthPicker()
        self.month.changed.connect(lambda _: self._recalc())
        form.addRow("Luna:", self.month)
        self.inputs: dict[str, NumField] = {}
        for key, label in FIELDS:
            f = NumField()
            f.textChanged.connect(self._recalc)
            self.inputs[key] = f
            form.addRow(label + ":", f)
        self.inputs["injected_lei"].setPlaceholderText("gol = kWh × preț")
        self.note = QLineEdit()
        form.addRow("Notă:", self.note)
        rl.addWidget(box)

        calc = QGroupBox("Calculat și verificat")
        self.calc_label = QLabel()
        self.calc_label.setTextFormat(Qt.RichText)
        self.calc_label.setWordWrap(True)
        self.calc_label.setMinimumHeight(190)
        self.calc_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        QVBoxLayout(calc).addWidget(self.calc_label)
        rl.addWidget(calc)

        btns = QHBoxLayout()
        btns.addStretch()
        self.del_btn = QPushButton("Șterge")
        self.del_btn.clicked.connect(self._delete)
        save = QPushButton("💾  Salvează factura")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        btns.addWidget(self.del_btn)
        btns.addWidget(save)
        rl.addLayout(btns)
        rl.addStretch()
        split.addWidget(right)
        split.setSizes([220, 600])

    # --- listă ------------------------------------------------------------
    def refresh(self, select: str | None = None) -> None:
        current = select or (self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None)
        invoices = self.repo.invoices()
        self.month.set_years(self.repo.years_with_data())
        self.list.blockSignals(True)
        self.list.clear()
        for inv in reversed(invoices):
            item = QListWidgetItem(month_label(inv.month))
            item.setData(Qt.UserRole, inv.month)
            self.list.addItem(item)
        self.list.blockSignals(False)
        target = next((i for i in range(self.list.count())
                       if self.list.item(i).data(Qt.UserRole) == current), 0 if invoices else None)
        if target is not None:
            self.list.setCurrentRow(target)
            self._select(self.list.item(target))
        else:
            self.new_invoice()

    def _select(self, item, _prev=None) -> None:
        if not item:
            return
        inv = self.repo.invoice(item.data(Qt.UserRole))
        if inv:
            self._fill(inv)

    def _fill(self, inv: Invoice) -> None:
        self.month.setValue(inv.month)
        for key, field in self.inputs.items():
            field.setValue(getattr(inv, key))
        self.note.setText(inv.note or "")
        self._recalc()

    def new_invoice(self) -> None:
        invoices = self.repo.invoices()
        if invoices:
            last = invoices[-1]
            _, end = month_bounds(last.month)
            y, m = (end.year + 1, 1) if end.month == 12 else (end.year, end.month + 1)
            inv = Invoice(month=f"{y:04d}-{m:02d}", index_start=last.index_end,
                          buy_price=last.buy_price, sell_price=last.sell_price)
        else:
            inv = Invoice(month=previous_month(self.month.value()))
        self.list.clearSelection()
        self._fill(inv)
        self.inputs["index_end"].setFocus()

    def _current(self) -> Invoice:
        inv = Invoice(month=self.month.value(), note=self.note.text().strip() or None)
        for key, field in self.inputs.items():
            setattr(inv, key, field.value())
        return inv

    # --- calcule în timp real -------------------------------------------
    def _recalc(self) -> None:
        inv = self._current()
        others = [i for i in self.repo.invoices() if i.month != inv.month] + [inv]
        first, last = month_bounds(inv.month)
        production = {d: v for d, (v, _s) in self.repo.production_between(first, last).items()}
        s = summarize([inv.month], production, self.repo.registers(), self.repo.readings(),
                      sorted(others, key=lambda i: i.month),
                      tolerance=Tolerance(self.repo.get_float_setting("tolerance_kwh", 2.0),
                                          self.repo.get_float_setting("tolerance_percent", 2.0)))[0]
        lines = [
            f"Consum din rețea: <b>{fmt(inv.consumed_kwh)} kWh</b> → de plată <b>{fmt(inv.cost_lei)} lei</b>",
            f"Primit pentru injectare: <b>{fmt(inv.injected_lei_effective)} lei</b>",
            f"Produs în aplicație: <b>{fmt(s.produced_kwh)} kWh</b> ({s.production_days}/{s.days_in_month} zile)",
            f"Consumat direct din panouri: <b>{fmt(s.self_consumed_kwh)} kWh</b> "
            f"(economie {fmt(s.self_consumed_value_lei)} lei)",
        ]
        if "import" in s.meter_deltas:
            lines.append(f"Contor consum în luna asta: {fmt(s.meter_deltas['import'])} kWh")
        if "export" in s.meter_deltas:
            lines.append(f"Contor injectare în luna asta: {fmt(s.meter_deltas['export'])} kWh")
        checks = [c for c in s.checks if c != "Nu este introdusă factura"]
        if checks:
            lines.append(f"<br><span style='color:{theme.c('warn_fg')}'><b>⚠ De verificat:</b><br>• "
                         + "<br>• ".join(checks) + "</span>")
        else:
            lines.append(f"<br><span style='color:{theme.c('ok_fg')}'><b>✓ Nicio diferență găsită</b></span>")
        self.calc_label.setText("<br>".join(lines))

    # --- salvare / ștergere ----------------------------------------------
    def _save(self) -> None:
        inv = self._current()
        bad = [label for key, label in FIELDS if self.inputs[key].text().strip()
               and self.inputs[key].value() is None]
        if bad:
            QMessageBox.warning(self, "Factură", "Valori invalide la: " + ", ".join(bad))
            return
        existing = self.repo.invoice(inv.month)
        selected = self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None
        if existing and selected != inv.month and not confirm(
                self, "Factură existentă", f"Există deja factura pentru {month_label(inv.month)}. O înlocuiesc?"):
            return
        self.repo.save_invoice(inv)
        self.refresh(select=inv.month)
        self.data_changed.emit()

    def _delete(self) -> None:
        month = self.month.value()
        if self.repo.invoice(month) and confirm(self, "Șterge", f"Ștergi factura pentru {month_label(month)}?"):
            self.repo.delete_invoice(month)
            self.refresh()
            self.data_changed.emit()
