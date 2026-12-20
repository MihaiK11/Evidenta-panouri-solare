"""Tab „Facturi”: cifrele de pe factura lunară FEE-Nord + rezultat și verificare.

* stânga: lista facturilor, cu rezultatul fiecărei luni
* mijloc: formularul, pe secțiuni, ca pe factura de hârtie
* dreapta: cât ieșim în plus în luna asta + lista verificărilor (✓ / ⚠)
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QVBoxLayout, QWidget)

from ..config import CURRENCY, MONTHS_RO
from ..core.calculations import Tolerance, month_bounds, previous_month, summarize, summarize_from_repo
from ..models import Invoice
from . import theme
from .common import MonthPicker, NumField, confirm, fmt

# cheie -> (etichetă, unitate, ajutor)
FIELDS = {
    "index_start": ("Index la începutul lunii", "kWh", "Primul index de pe factură (de obicei = indexul de "
                                                       "sfârșit de pe factura trecută)."),
    "index_end": ("Index la sfârșitul lunii", "kWh", "Al doilea index de pe factură."),
    "buy_price": ("Preț energie cumpărată", "lei/kWh", "Tariful pe care îl plătiți pentru 1 kWh luat din rețea."),
    "injected_kwh": ("kWh achitați de FEE-Nord", "kWh", "„Achitat FEE-Nord (kW)” — energia vândută în rețea."),
    "sell_price": ("Preț energie vândută", "lei/kWh", "Cât plătește FEE-Nord pentru 1 kWh dat în rețea."),
    "injected_lei": ("Suma primită", "lei", "„Achitat FEE-Nord (lei)”. Dacă o lași goală, se calculează "
                                           "kWh × preț."),
    "retained_kwh": ("kWh reținuți de FEE-Nord", "kWh", "Energie dată în rețea, dar neplătită (dacă apare pe factură)."),
    "retained_lei": ("Lei reținuți", "lei", "Valoarea energiei reținute."),
    "compensation_lei": ("Compensație de la stat", "lei", "Dacă există pe factură."),
    "adjustment_lei": ("Alte corecții ale soldului", "lei", "Orice altă sumă care schimbă soldul (+ sau −)."),
}
SECTIONS = [
    ("⬇  Energia cumpărată din rețea", "consumed", ["index_start", "index_end", "buy_price"]),
    ("⬆  Energia vândută în rețea", "injected", ["injected_kwh", "sell_price", "injected_lei"]),
]
MORE = ["retained_kwh", "retained_lei", "compensation_lei", "adjustment_lei"]


def month_label(month: str) -> str:
    return f"{MONTHS_RO[int(month[5:7]) - 1]} {month[:4]}"


def _signed(v: float) -> str:
    return f"{'+' if v >= 0 else '−'}{fmt(abs(v))}"


class Section(QFrame):
    def __init__(self, title: str, color_key: str):
        super().__init__()
        self.setObjectName("Card")
        self.setStyleSheet(f"QFrame#Card {{ border-left: 4px solid {theme.c(color_key)}; }}")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 10, 14, 12)
        self.lay.setSpacing(6)
        t = QLabel(title)
        f = QFont(t.font())
        f.setBold(True)
        f.setPointSize(f.pointSize() + 1)
        t.setFont(f)
        self.lay.addWidget(t)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(4)
        self.lay.addLayout(self.grid)
        self.result = QLabel("")
        self.result.setTextFormat(Qt.RichText)
        self.lay.addWidget(self.result)
        self._row = 0

    def add_field(self, key: str, field: NumField) -> None:
        label, unit, help_ = FIELDS[key]
        name = QLabel(label)
        name.setToolTip(help_)
        u = QLabel(unit)
        u.setObjectName("Muted")
        field.setToolTip(help_)
        self.grid.addWidget(name, self._row, 0)
        self.grid.addWidget(field, self._row, 1)
        self.grid.addWidget(u, self._row, 2)
        self._row += 1


class InvoicesTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        root = QVBoxLayout(self)
        root.setSpacing(10)

        intro = QFrame()
        intro.setObjectName("Card")
        il = QHBoxLayout(intro)
        il.setContentsMargins(16, 10, 16, 10)
        txt = QLabel("<b>Ce e aici:</b> o dată pe lună treci cifrele de pe factura FEE-Nord. "
                     "Aplicația calculează cât ați plătit, cât ați primit și cât ieșiți în plus, "
                     "și <b>verifică factura</b> față de contor și aplicația Solarman.")
        txt.setWordWrap(True)
        il.addWidget(txt, 1)
        new_btn = QPushButton("＋  Factură nouă")
        new_btn.setProperty("primary", True)
        new_btn.clicked.connect(self.new_invoice)
        il.addWidget(new_btn)
        root.addWidget(intro)

        split = QSplitter(Qt.Horizontal)

        # --- lista facturilor
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        lt = QLabel("Facturi introduse")
        lt.setObjectName("CardTitle")
        ll.addWidget(lt)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._select)
        ll.addWidget(self.list)
        split.addWidget(left)

        # --- formular
        mid_inner = QWidget()
        ml = QVBoxLayout(mid_inner)
        ml.setContentsMargins(0, 0, 6, 0)
        ml.setSpacing(10)
        head = QHBoxLayout()
        h = QLabel("Factura pe luna")
        hf = QFont(h.font())
        hf.setBold(True)
        hf.setPointSize(hf.pointSize() + 2)
        h.setFont(hf)
        head.addWidget(h)
        self.month = MonthPicker()
        self.month.changed.connect(lambda _: self._recalc())
        head.addWidget(self.month)
        head.addStretch()
        ml.addLayout(head)

        self.inputs: dict[str, NumField] = {}
        self.sections: dict[str, Section] = {}
        for title, color, keys in SECTIONS:
            sec = Section(title, color)
            for key in keys:
                f = NumField()
                f.textChanged.connect(self._recalc)
                self.inputs[key] = f
                sec.add_field(key, f)
            self.sections[color] = sec
            ml.addWidget(sec)
        self.inputs["injected_lei"].setPlaceholderText("gol = kWh × preț")

        self.more_btn = QPushButton("▸  Mai rar: reținut, compensații, corecții")
        self.more_btn.setFlat(True)
        self.more_btn.setStyleSheet("text-align:left")
        self.more_btn.clicked.connect(lambda: self._toggle_more())
        ml.addWidget(self.more_btn)
        self.more = Section("Altele", "accent")
        for key in MORE:
            f = NumField()
            f.textChanged.connect(self._recalc)
            self.inputs[key] = f
            self.more.add_field(key, f)
        self.more.setVisible(False)
        ml.addWidget(self.more)

        self.note = QLineEdit()
        self.note.setPlaceholderText("Notă (opțional)")
        ml.addWidget(self.note)
        btns = QHBoxLayout()
        self.del_btn = QPushButton("Șterge factura")
        self.del_btn.clicked.connect(self._delete)
        save = QPushButton("💾  Salvează factura")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        btns.addWidget(self.del_btn)
        btns.addStretch()
        btns.addWidget(save)
        ml.addLayout(btns)
        ml.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(mid_inner)
        split.addWidget(scroll)

        # --- rezultat + verificări
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        rl.setSpacing(10)
        self.res_box = QFrame()
        self.res_box.setObjectName("Card")
        rb = QVBoxLayout(self.res_box)
        rb.setContentsMargins(16, 12, 16, 12)
        self.res_title = QLabel("Rezultatul lunii")
        self.res_title.setObjectName("CardTitle")
        self.res_value = QLabel("—")
        vf = QFont(self.res_value.font())
        vf.setPointSize(vf.pointSize() + 10)
        vf.setBold(True)
        self.res_value.setFont(vf)
        self.res_lines = QLabel()
        self.res_lines.setTextFormat(Qt.RichText)
        self.res_lines.setWordWrap(True)
        rb.addWidget(self.res_title)
        rb.addWidget(self.res_value)
        rb.addWidget(self.res_lines)
        rl.addWidget(self.res_box)

        self.chk_box = QFrame()
        self.chk_box.setObjectName("Card")
        cb = QVBoxLayout(self.chk_box)
        cb.setContentsMargins(16, 12, 16, 12)
        ct = QLabel("Verificarea facturii")
        ct.setObjectName("CardTitle")
        cb.addWidget(ct)
        self.chk = QLabel()
        self.chk.setTextFormat(Qt.RichText)
        self.chk.setWordWrap(True)
        self.chk.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        cb.addWidget(self.chk)
        rl.addWidget(self.chk_box)
        rl.addStretch()
        split.addWidget(right)
        split.setSizes([230, 520, 450])
        root.addWidget(split, 1)

    # --- listă -----------------------------------------------------------------
    def refresh(self, select: str | None = None) -> None:
        current = select or (self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None)
        invoices = self.repo.invoices()
        self.month.set_years(self.repo.years_with_data())
        summaries = {s.month: s for s in summarize_from_repo(self.repo, [i.month for i in invoices])} \
            if invoices else {}
        self.list.blockSignals(True)
        self.list.clear()
        bold = QFont(self.list.font())
        bold.setBold(True)
        for inv in reversed(invoices):
            s = summaries.get(inv.month)
            gain = s.gain_lei if s else None
            mark = "   ⚠ de verificat" if s and s.checks else ""
            item = QListWidgetItem(f"{month_label(inv.month)}{mark}\n"
                                   f"   {_signed(gain) + ' lei' if gain is not None else '—'}")
            item.setData(Qt.UserRole, inv.month)
            if gain is not None:
                item.setForeground(theme.qc("ok_fg" if gain >= 0 else "warn_fg"))
            if s and s.checks:
                item.setToolTip("De verificat:\n" + "\n".join(f"• {c}" for c in s.checks))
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
        if item:
            inv = self.repo.invoice(item.data(Qt.UserRole))
            if inv:
                self._fill(inv)

    def _fill(self, inv: Invoice) -> None:
        for f in self.inputs.values():
            f.blockSignals(True)
        self.month.setValue(inv.month)
        for key, field in self.inputs.items():
            field.setValue(getattr(inv, key))
        for f in self.inputs.values():
            f.blockSignals(False)
        self.note.setText(inv.note or "")
        self._toggle_more(any(getattr(inv, k) for k in MORE))
        self._recalc()

    def _toggle_more(self, show: bool | None = None) -> None:
        show = (not self.more.isVisible()) if show is None else show
        self.more.setVisible(show)
        self.more_btn.setText(("▾" if show else "▸") + "  Mai rar: reținut, compensații, corecții")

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
        self.list.setCurrentRow(-1)
        self._fill(inv)
        self.inputs["index_end"].setFocus()

    def _current(self) -> Invoice:
        inv = Invoice(month=self.month.value(), note=self.note.text().strip() or None)
        for key, field in self.inputs.items():
            setattr(inv, key, field.value())
        return inv

    # --- calcule în timp real -------------------------------------------------------
    def _recalc(self) -> None:
        inv = self._current()
        others = [i for i in self.repo.invoices() if i.month != inv.month] + [inv]
        first, last = month_bounds(inv.month)
        production = {d: v for d, (v, _s) in self.repo.production_between(first, last).items()}
        tol = Tolerance(self.repo.get_float_setting("tolerance_kwh", 2.0),
                        self.repo.get_float_setting("tolerance_percent", 2.0))
        s = summarize([inv.month], production, self.repo.registers(), self.repo.readings(),
                      sorted(others, key=lambda i: i.month), tolerance=tol)[0]
        ok, warn, muted = theme.c("ok_fg"), theme.c("warn_fg"), theme.c("muted")

        # rezultate pe secțiuni
        if inv.consumed_kwh is not None:
            cost = f" → de plată <b>{fmt(inv.cost_lei)} lei</b>" if inv.cost_lei is not None else ""
            color = warn if inv.consumed_kwh < 0 else theme.c("text")
            self.sections["consumed"].result.setText(
                f"<span style='color:{color}'>= Consumat <b>{fmt(inv.consumed_kwh, 0)} kWh</b>{cost}</span>")
        else:
            self.sections["consumed"].result.setText(f"<span style='color:{muted}'>Completează indexurile</span>")
        if inv.injected_lei_effective is not None:
            auto = " (calculat)" if inv.injected_lei is None else ""
            self.sections["injected"].result.setText(
                f"= Primit <b>{fmt(inv.injected_lei_effective)} lei</b>{auto}")
        else:
            self.sections["injected"].result.setText("")

        # rezultatul lunii
        self.res_title.setText(f"Rezultatul pe {month_label(inv.month).lower()}")
        if s.gain_lei is not None:
            self.res_value.setText(f"{_signed(s.gain_lei)} {CURRENCY}")
            self.res_value.setStyleSheet(f"color:{ok if s.gain_lei >= 0 else warn}")
        else:
            self.res_value.setText("—")
            self.res_value.setStyleSheet("")
        rows = [
            ("+ Primit pe energia vândută", s.income_lei),
            ("+ Economisit (folosit direct din panouri)", s.self_consumed_value_lei),
            ("− Plătit pe energia cumpărată", s.cost_lei),
        ]
        lines = "".join(f"<tr><td>{n}</td><td align='right'>&nbsp;&nbsp;"
                        f"{fmt(v) + ' lei' if v is not None else '—'}</td></tr>" for n, v in rows)
        prod = (f"Produs în aplicație: <b>{fmt(s.produced_kwh, 0)} kWh</b>, din care folosit direct "
                f"<b>{fmt(s.self_consumed_kwh, 0)} kWh</b>" if s.produced_kwh is not None
                else "Nu sunt date de producție pentru luna asta.")
        self.res_lines.setText(f"<table width='100%'>{lines}</table>"
                               f"<p style='color:{muted}'>{prod}</p>")

        # verificări, ca listă ✓ / ⚠ / –
        items = []

        def add(status, text):
            icon, color = {"ok": ("✓", ok), "warn": ("⚠", warn), "na": ("–", muted)}[status]
            items.append(f"<tr><td valign='top' style='color:{color}'><b>{icon}</b>&nbsp;</td>"
                         f"<td style='color:{color if status != 'ok' else theme.c('text')}'>{text}</td></tr>")

        prev = next((i for i in sorted(others, key=lambda i: i.month, reverse=True)
                     if i.month < inv.month), None)
        if prev and prev.index_end is not None and inv.index_start is not None:
            if abs(prev.index_end - inv.index_start) <= 0.5:
                add("ok", f"Indexul de început continuă factura din {month_label(prev.month).lower()}")
            else:
                add("warn", f"Indexul de început ({inv.index_start:g}) ≠ sfârșitul facturii din "
                            f"{month_label(prev.month).lower()} ({prev.index_end:g})")
        else:
            add("na", "Continuitatea indexului: nu e factură în luna anterioară")

        for key, what in (("consumed", "Consumul"), ("injected", "Energia vândută")):
            vals = s.sources.get(key, {})
            meter = next((v for k, v in vals.items() if k.startswith("Contor")), None)
            bill = vals.get("Factură")
            if meter is None:
                add("na", f"{what}: nu sunt citiri de contor pentru luna asta")
            elif bill is None:
                add("na", f"{what}: lipsește de pe factură")
            elif key in s.mismatches:
                add("warn", f"{what}: factura {fmt(bill, 0)} kWh, contorul {fmt(meter, 0)} kWh")
            else:
                add("ok", f"{what} se potrivește cu contorul ({fmt(bill, 0)} kWh)")

        if inv.injected_lei is not None and inv.injected_kwh is not None and inv.sell_price is not None:
            expected = inv.injected_kwh * inv.sell_price
            if abs(expected - inv.injected_lei) <= tol.lei:
                add("ok", "Suma primită = kWh × preț")
            else:
                add("warn", f"Suma primită {fmt(inv.injected_lei)} lei ≠ {fmt(inv.injected_kwh, 0)} × "
                            f"{inv.sell_price:g} = {fmt(expected)} lei")
        else:
            add("na", "Suma primită: se calculează automat din kWh × preț")

        if s.produced_kwh is not None and s.injected_kwh is not None:
            if s.injected_kwh > s.produced_kwh * 1.02 + 2:
                add("warn", f"Vândut ({fmt(s.injected_kwh, 0)} kWh) mai mult decât produs "
                            f"({fmt(s.produced_kwh, 0)} kWh) — producția din aplicație e incompletă?")
            else:
                add("ok", "Vândut mai puțin decât produs")
        today = date.today()
        if last < today:
            elapsed = s.days_in_month          # luna s-a terminat
        elif first < today:
            elapsed = (today - first).days     # zile încheiate până ieri
        else:
            elapsed = 0
        if elapsed > 0:
            if s.production_days >= elapsed:
                add("ok", "Producția din aplicație are toate zilele"
                    + ("" if elapsed == s.days_in_month else " de până acum"))
            else:
                add("warn", f"Producția din aplicație: lipsesc {elapsed - s.production_days} zile")
        if "produced" in s.mismatches:
            add("warn", "Producția: " + s.mismatches["produced"])
        self.chk.setText(f"<table cellspacing='3'>{''.join(items)}</table>")
        # QLabel cu text bogat + word wrap nu-și calculează singur înălțimea corect
        self.chk.setMinimumHeight(self.chk.heightForWidth(max(self.chk.width(), 380)) + 8)

    # --- salvare / ștergere ---------------------------------------------------------
    def _save(self) -> None:
        inv = self._current()
        bad = [FIELDS[k][0] for k, f in self.inputs.items() if f.text().strip() and f.value() is None]
        if bad:
            QMessageBox.warning(self, "Factură", "Valori invalide la: " + ", ".join(bad))
            return
        existing = self.repo.invoice(inv.month)
        selected = self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None
        if existing and selected != inv.month and not confirm(
                self, "Factură existentă", f"Există deja factura pe {month_label(inv.month)}. O înlocuiesc?"):
            return
        self.repo.save_invoice(inv)
        self.refresh(select=inv.month)
        self.data_changed.emit()

    def _delete(self) -> None:
        month = self.month.value()
        if self.repo.invoice(month) and confirm(self, "Șterge", f"Ștergi factura pe {month_label(month)}?"):
            self.repo.delete_invoice(month)
            self.refresh()
            self.data_changed.emit()
