"""Pagina „Facturi”: cifrele de pe factura lunară FEE-Nord + rezultat și verificare.

* stânga: lista facturilor, cu rezultatul fiecărei luni
* mijloc: formularul, pe secțiuni, ca pe factura de hârtie
* dreapta: cât ieșim în plus în luna asta + lista verificărilor (✓ / ⚠)
"""
from __future__ import annotations

import sqlite3
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QVBoxLayout, QWidget)

from ...config import CURRENCY, MONTHS_RO
from ...core.calculations import month_bounds, previous_month, summarize_from_repo, Tolerance
from ...core.format import fmt, fmt_exact, month_label, signed
from ...models import Invoice, InvoiceLine
from .. import theme
from ..widgets import confirm, MonthPicker, NumField, PageHeader, set_banner
from .invoice_lines import LinesEditor

# cheie -> (etichetă, unitate, ajutor)
FIELDS = {
    "index_start": ("Index la începutul lunii", "kWh", "Primul index de pe factură (de obicei = indexul de "
                                                       "sfârșit de pe factura trecută)."),
    "index_end": ("Index la sfârșitul lunii", "kWh", "Al doilea index de pe factură."),
    "buy_price": ("Preț energie cumpărată", "lei/kWh", "Tariful pe care îl plătiți pentru 1 kWh luat din rețea."),
    "injected_kwh": ("kWh vânduți (Cantitate)", "kWh", "Din „Act de achiziție a mărfurilor” FEE-Nord: "
                                                       "coloana „Cantitate” (kWh)."),
    "sell_price": ("Preț unitar", "lei/kWh", "Din actul de achiziție: „Preț unitar, lei” — cât plătește "
                                            "FEE-Nord pentru 1 kWh."),
    "injected_lei": ("Valoare (suma primită)", "lei", "Din actul de achiziție: „Valoare, lei”. Aceeași sumă apare "
                                                     "pe factura lunii următoare la „Achitat după efectuarea "
                                                     "calculului”. Dacă o lași goală, se calculează kWh × preț."),
    "retained_kwh": ("kWh reținuți de FEE-Nord", "kWh", "Energie dată în rețea, dar neplătită (dacă apare pe factură)."),
    "retained_lei": ("Lei reținuți", "lei", "Valoarea energiei reținute."),
    "compensation_lei": ("Compensație de la stat", "lei", "Dacă există pe factură."),
    "adjustment_lei": ("Alte corecții ale soldului", "lei", "Orice altă sumă care schimbă soldul (+ sau −)."),
}
SECTIONS = [
    ("⬇  Energia cumpărată din rețea", "consumed", []),   # rândurile -> LinesEditor
    ("⬆  Energia vândută — din „Actul de achiziție” FEE-Nord", "injected",
     ["injected_kwh", "sell_price", "injected_lei"]),
]
MORE = ["retained_kwh", "retained_lei", "compensation_lei", "adjustment_lei"]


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

        header = PageHeader("Facturi", "O dată pe lună: cifrele de pe factura FEE-Nord și din actul de achiziție")
        new_btn = QPushButton("＋  Factură nouă")
        new_btn.setProperty("primary", True)
        new_btn.clicked.connect(self.new_invoice)
        header.actions.addWidget(new_btn)
        root.addWidget(header)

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
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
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
        prev_btn = QPushButton("◀")
        prev_btn.setFixedWidth(36)
        prev_btn.setToolTip("Factura lunii anterioare")
        prev_btn.clicked.connect(lambda: self._shift_month(-1))
        self.month = MonthPicker()
        self.month.changed.connect(self._month_changed)
        next_btn = QPushButton("▶")
        next_btn.setFixedWidth(36)
        next_btn.setToolTip("Factura lunii următoare")
        next_btn.clicked.connect(lambda: self._shift_month(1))
        for w in (prev_btn, self.month, next_btn):
            head.addWidget(w)
        head.addStretch()
        ml.addLayout(head)
        # banda care spune clar ce faci: corectezi o factură salvată sau scrii una nouă
        self.mode_label = QLabel()
        self.mode_label.setTextFormat(Qt.RichText)
        self.mode_label.setWordWrap(True)
        ml.addWidget(self.mode_label)

        self.inputs: dict[str, NumField] = {}
        self.sections: dict[str, Section] = {}
        for title, color, keys in SECTIONS:
            sec = Section(title, color)
            for key in keys:
                f = NumField()
                f.textChanged.connect(self._edited)
                self.inputs[key] = f
                sec.add_field(key, f)
            if color == "injected":
                hint = QLabel("Actul vine de obicei la mijlocul lunii următoare. Trece-l la <b>luna în care "
                              "s-a produs energia</b> (ex. actul din 18 decembrie → noiembrie).")
                hint.setObjectName("Muted")
                hint.setWordWrap(True)
                sec.lay.insertWidget(1, hint)
                self.nothing_sold = QCheckBox("Luna asta nu s-a primit nimic (n-a venit act)")
                self.nothing_sold.setToolTip("De exemplu iarna, fără lumină, când totul s-a consumat în casă.\n"
                                             "Pune 0 kWh și 0 lei la energia vândută, ca luna să se "
                                             "calculeze corect (fără să pară că lipsește actul).")
                self.nothing_sold.toggled.connect(self._nothing_sold_toggled)
                sec.lay.insertWidget(2, self.nothing_sold)
            if color == "consumed":
                self.lines_editor = LinesEditor()
                self.lines_editor.month_getter = lambda: self.month.value()
                self.lines_editor.changed.connect(self._edited)
                sec.lay.insertWidget(1, self.lines_editor)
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
            f.textChanged.connect(self._edited)
            self.inputs[key] = f
            self.more.add_field(key, f)
        self.more.setVisible(False)
        ml.addWidget(self.more)

        self.note = QLineEdit()
        self.note.setPlaceholderText("Notă (opțional)")
        self.note.textChanged.connect(self._edited)
        ml.addWidget(self.note)
        # greșelile apar chiar lângă butonul de salvare, pe înțeles
        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.RichText)
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        ml.addStretch()
        btns = QHBoxLayout()
        self.del_btn = QPushButton("Șterge factura")
        self.del_btn.clicked.connect(self._delete)
        self.save_btn = QPushButton("Salvează factura")
        self.save_btn.setProperty("primary", True)
        self.save_btn.clicked.connect(self._save)
        btns.addWidget(self.del_btn)
        btns.addStretch()
        btns.addWidget(self.save_btn)
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(mid_inner)
        form = QWidget()                     # formularul se derulează, butoanele rămân mereu la vedere
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        fl.addWidget(scroll, 1)
        fl.addWidget(self.error_label)
        fl.addLayout(btns)
        split.addWidget(form)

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
        left.setMinimumWidth(165)
        right.setMinimumWidth(280)
        split.setSizes([170, 680, 320])
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        # starea formularului
        self._loaded_month: str | None = None   # factura salvată afișată; None = factură nouă
        self._move_from: str | None = None      # factura salvată care se mută pe altă lună
        self._dirty = False                     # modificări nesalvate
        self._filling = False
        self._started = False
        self._saved: tuple[str, str] | None = None   # (luna, mesajul „Am salvat…”)

    # --- listă -----------------------------------------------------------------
    def refresh(self, select: str | None = None) -> None:
        """Reconstruiește lista fără să piardă factura la care lucrai (și nici modificările)."""
        self._filling = True
        self.month.set_years(self.repo.years_with_data())
        self._filling = False
        if select:
            inv = self.repo.invoice(select)
            if inv:
                self._fill(inv, loaded=True)
        elif not self._started:
            invoices = self.repo.invoices()
            if invoices:
                self._fill(invoices[-1], loaded=True)
            else:
                self.new_invoice()
        elif self._loaded_month is not None and not self._dirty:
            inv = self.repo.invoice(self._loaded_month)
            if inv:
                self._fill(inv, loaded=True)      # poate s-a schimbat din alt loc
            else:
                self.new_invoice()                 # a fost ștearsă
        self._started = True
        self._rebuild_list()
        self._recalc()

    def _rebuild_list(self) -> None:
        invoices = self.repo.invoices()
        summaries = {s.month: s for s in summarize_from_repo(self.repo, [i.month for i in invoices])} \
            if invoices else {}
        self.list.blockSignals(True)
        self.list.clear()
        bold = QFont(self.list.font())
        bold.setBold(True)
        current_row = None
        if self._loaded_month is None:
            item = QListWidgetItem(f"🆕  {month_label(self.month.value())}\n   factură nouă, nesalvată")
            item.setData(Qt.UserRole, "__new__")
            item.setFont(bold)
            item.setForeground(theme.qc("accent"))
            self.list.addItem(item)
            current_row = 0
        year = None
        for inv in reversed(invoices):
            if inv.month[:4] != year:
                year = inv.month[:4]
                head = QListWidgetItem(f"— {year} —")
                head.setFlags(Qt.NoItemFlags)
                head.setFont(bold)
                head.setForeground(theme.qc("muted"))
                self.list.addItem(head)
            s = summaries.get(inv.month)
            gain = s.gain_lei if s else None
            mark = "  ⚠" if s and s.checks else ""
            item = QListWidgetItem(f"{MONTHS_RO[int(inv.month[5:7]) - 1]}{mark}\n"
                                   f"   {signed(gain) + ' lei' if gain is not None else '—'}")
            item.setData(Qt.UserRole, inv.month)
            if gain is not None:
                item.setForeground(theme.qc("ok_fg" if gain >= 0 else "warn_fg"))
            if s and s.checks:
                item.setToolTip("De verificat:\n" + "\n".join(f"• {c}" for c in s.checks))
            self.list.addItem(item)
            if inv.month == self._loaded_month:
                current_row = self.list.count() - 1
        if current_row is not None:
            self.list.setCurrentRow(current_row)
        else:
            self.list.setCurrentRow(-1)
        self.list.blockSignals(False)

    def _select(self, item, _prev=None) -> None:
        month = item.data(Qt.UserRole) if item else None
        if not month or month == "__new__" or month == self._loaded_month:
            return
        if not self._discard_ok():
            self._rebuild_list()                   # rămâne selectată factura de dinainte
            return
        inv = self.repo.invoice(month)
        if inv:
            self._fill(inv, loaded=True)
            self._rebuild_list()

    def _discard_ok(self) -> bool:
        return not self._dirty or confirm(
            self, "Modificări nesalvate",
            f"Ai modificări nesalvate la factura pe "
            f"{month_label(self._loaded_month or self._shown_new_month()).lower()}. Renunți la ele?")

    def _fill(self, inv: Invoice, loaded: bool) -> None:
        self._filling = True
        self._clear_errors()
        if self._saved and (not loaded or self._saved[0] != inv.month):
            self._saved = None
        self.month.setValue(inv.month)
        for key, field in self.inputs.items():
            field.setValue(getattr(inv, key))
        lines = inv.lines or ([InvoiceLine(inv.index_start, inv.index_end, inv.buy_price)]
                              if any(v is not None for v in (inv.index_start, inv.index_end, inv.buy_price))
                              else [])
        self.lines_editor.set_lines(lines)
        self.note.setText(inv.note or "")
        nothing = inv.injected_kwh == 0 and not inv.injected_lei
        self.nothing_sold.setChecked(nothing)
        self._set_sold_enabled(not nothing)
        self._toggle_more(any(getattr(inv, k) for k in MORE))
        self._loaded_month = inv.month if loaded else None
        self._move_from = None
        self._dirty = False
        self._filling = False
        self._update_mode()
        self._recalc()

    def _edited(self, *_args) -> None:
        if not self._filling:
            self._saved = None
            self._clear_errors()
        if not self._filling and not self._dirty:
            self._dirty = True
            self._update_mode()
        if not self._filling:
            self._recalc()

    def _update_mode(self) -> None:
        month = month_label(self.month.value())
        if self._loaded_month is None:
            moved = (f" — mutată de pe {month_label(self._move_from).lower()}"
                     if self._move_from else "")
            text = f"🆕 &nbsp;<b>Factură NOUĂ pe {month.lower()}</b>{moved} — încă nesalvată"
            color = "injected"
            self.save_btn.setText("Salvează factura nouă")
            self.del_btn.setText("Renunță")
        else:
            text = f"✏️ &nbsp;Corectezi factura <b>salvată</b> pe <b>{month.lower()}</b>"
            if self._dirty:
                text += f" — <span style='color:{theme.c('warn_fg')}'>modificări nesalvate</span>"
            color = "accent"
            if self._saved and self._saved[0] == self._loaded_month and not self._dirty:
                text, color = self._saved[1], "ok_fg"
            self.save_btn.setText("Salvează modificările")
            self.del_btn.setText("Șterge factura")
        set_banner(self.mode_label, text, color)

    def _toggle_more(self, show: bool | None = None) -> None:
        show = (not self.more.isVisible()) if show is None else show
        self.more.setVisible(show)
        self.more_btn.setText(("▾" if show else "▸") + "  Mai rar: reținut, compensații, corecții")

    def _set_sold_enabled(self, on: bool) -> None:
        for key in ("injected_kwh", "sell_price", "injected_lei"):
            self.inputs[key].setEnabled(on)

    def _nothing_sold_toggled(self, checked: bool) -> None:
        if self._filling:
            return
        self._filling = True
        if checked:
            self.inputs["injected_kwh"].setValue(0)
            self.inputs["injected_lei"].setValue(0)
        else:
            self.inputs["injected_kwh"].setValue(None)
            self.inputs["injected_lei"].setValue(None)
        self._filling = False
        self._set_sold_enabled(not checked)
        self._edited()

    def open_month(self, month: str) -> None:
        """Din „De făcut”: factura pe luna asta (se deschide sau începe una nouă)."""
        if self.month.value() != month:
            self.month.setValue(month)

    # --- luna facturii ------------------------------------------------------------
    def _prefilled(self, month: str) -> Invoice:
        """Factură nouă: indexul de început și prețurile vin din factura de dinainte."""
        prev = next((i for i in reversed(self.repo.invoices()) if i.month < month), None)
        if prev is None:
            return Invoice(month=month)
        last_price = prev.lines[-1].price if prev.lines else prev.buy_price
        return Invoice(month=month, index_start=prev.index_end, buy_price=last_price,
                       sell_price=prev.sell_price)

    def _shift_month(self, delta: int) -> None:
        y, m = map(int, self.month.value().split("-"))
        m += delta
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
        self.month.setValue(f"{y:04d}-{m:02d}")

    def _month_changed(self, month: str) -> None:
        if self._filling:
            return
        if month == self._loaded_month:
            self._update_mode()
            self._recalc()
            return
        existing = self.repo.invoice(month)
        back = self._loaded_month or self._shown_new_month()
        if existing:
            # există factură pe luna aleasă -> o deschidem
            if not self._discard_ok():
                self._set_month_silently(back)
                return
            self._fill(existing, loaded=True)
        elif self._loaded_month is None:
            # scrii o factură nouă și doar îi alegi luna -> păstrăm ce ai scris
            if not self.lines_editor.lines():
                pre = self._prefilled(month)
                self._filling = True
                self.lines_editor.set_lines([InvoiceLine(pre.index_start, None, pre.buy_price)]
                                            if pre.index_start is not None else [])
                self.inputs["sell_price"].setValue(pre.sell_price)
                self._filling = False
            self._update_mode()
            self._recalc()
        elif self._dirty:
            # ai schimbat o factură salvată și alegi o lună fără factură: muți sau începi alta?
            box = QMessageBox(self)
            box.setWindowTitle("Altă lună")
            box.setText(f"Pe {month_label(month).lower()} nu e încă factură.")
            move = box.addButton(f"Mută factura asta pe {month_label(month).lower()}", QMessageBox.AcceptRole)
            new = box.addButton(f"Factură nouă pe {month_label(month).lower()}", QMessageBox.ActionRole)
            box.addButton("Anulează", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is move:
                self._move_from = self._loaded_month
                self._loaded_month = None
                self._update_mode()
                self._recalc()
            elif box.clickedButton() is new:
                self._fill(self._prefilled(month), loaded=False)
            else:
                self._set_month_silently(back)
                return
        else:
            self._fill(self._prefilled(month), loaded=False)
        self._new_month = month if self._loaded_month is None else None
        self._rebuild_list()

    def _shown_new_month(self) -> str:
        return getattr(self, "_new_month", None) or self.month.value()

    def _set_month_silently(self, month: str) -> None:
        self._filling = True
        self.month.setValue(month)
        self._filling = False

    def new_invoice(self) -> None:
        if self._started and not self._discard_ok():
            return
        invoices = self.repo.invoices()
        if invoices:
            _, end = month_bounds(invoices[-1].month)
            month = f"{end.year + (end.month == 12):04d}-{end.month % 12 + 1:02d}"
            while self.repo.invoice(month):        # nu dăm peste o factură deja salvată
                y, m = int(month[:4]), int(month[5:7])
                month = f"{y + (m == 12):04d}-{m % 12 + 1:02d}"
        else:
            month = previous_month(f"{date.today():%Y-%m}")
        self._fill(self._prefilled(month), loaded=False)
        self._new_month = month
        if self._started:
            self._rebuild_list()
        self.lines_editor.focus_end()

    def _current(self) -> Invoice:
        inv = Invoice(month=self.month.value(), note=self.note.text().strip() or None)
        for key, field in self.inputs.items():
            setattr(inv, key, field.value())
        inv.lines = self.lines_editor.lines()
        inv.normalize()
        return inv

    # --- calcule în timp real -------------------------------------------------------
    def _recalc(self) -> None:
        inv = self._current()
        others = [i for i in self.repo.invoices() if i.month != inv.month] + [inv]
        first, last = month_bounds(inv.month)
        tol = Tolerance(self.repo.get_float_setting("tolerance_kwh", 2.0),
                        self.repo.get_float_setting("tolerance_percent", 2.0))
        [s] = summarize_from_repo(self.repo, [inv.month], invoices=sorted(others, key=lambda i: i.month))
        ok, warn, muted = theme.c("ok_fg"), theme.c("warn_fg"), theme.c("muted")

        # rezultate pe secțiuni
        if inv.consumed_kwh is not None:
            cost = f" → de plată <b>{fmt(inv.cost_lei)} lei</b>" if inv.cost_lei is not None else ""
            if len(inv.lines) > 1 and inv.buy_price is not None:
                cost += f" (preț mediu {fmt(inv.buy_price, 3)} lei/kWh)"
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
            self.res_value.setText(f"{signed(s.gain_lei)} {CURRENCY}")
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
                add("warn", f"Indexul de început ({fmt_exact(inv.index_start)}) ≠ sfârșitul facturii din "
                            f"{month_label(prev.month).lower()} ({fmt_exact(prev.index_end)})")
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
                            f"{fmt_exact(inv.sell_price)} = {fmt(expected)} lei")
        else:
            add("na", "Suma primită: se calculează automat din kWh × preț")

        if s.produced_kwh is not None and s.injected_kwh is not None:
            if s.injected_kwh > s.produced_kwh:
                unsolved = any(c.startswith("S-a vândut") for c in s.checks)
                add("warn" if unsolved else "na", s.self_note or "Vândut mai mult decât produs, după act")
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
    def _clear_errors(self) -> None:
        if not self.error_label.isHidden():
            self.error_label.setVisible(False)
            self.lines_editor.clear_marks()

    def _show_errors(self, errors: list[tuple[QWidget | None, str]]) -> None:
        items = "".join(f"<li>{text}</li>" for _w, text in errors)
        n = "o greșeală" if len(errors) == 1 else f"{len(errors)} greșeli"
        self.error_label.setText(f"<b>✗ Factura NU s-a salvat</b> — {n} de corectat (câmpurile cu roșu):"
                                 f"<ul style='margin:4px 0 0 -20px'>{items}</ul>")
        self.error_label.setStyleSheet(f"background:{theme.c('warn_bg')}; color:{theme.c('warn_fg')}; "
                                       f"border-left:4px solid {theme.c('warn_fg')}; border-radius:4px; "
                                       "padding:7px 10px;")
        self.error_label.setVisible(True)
        fields = [w for w, _t in errors if w is not None]
        for w in fields:
            w.mark(True)
        if fields:
            fields[0].setFocus()
            fields[0].selectAll()
            self.scroll.ensureWidgetVisible(fields[0], 20, 60)

    def _errors(self) -> list[tuple[QWidget | None, str]]:
        out: list = list(self.lines_editor.errors())
        for key, f in self.inputs.items():
            if f.is_invalid():
                out.append((f, f"{FIELDS[key][0]}: „{f.text().strip()}” nu e un număr."))
        if not out and self._is_empty():
            out.append((self.lines_editor.rows[-1]["end"],
                        "Nu e completat nimic. Scrie cel puțin indexul de sfârșit sau energia vândută."))
        return out

    def _is_empty(self) -> bool:
        """Indexul de început și prețurile vin singure din factura trecută, deci nu contează."""
        filled = any(rw["end"].value() is not None for rw in self.lines_editor.rows)
        return not filled and all(f.value() is None for k, f in self.inputs.items() if k != "sell_price")

    def _warnings(self, inv: Invoice) -> list[str]:
        out = self.lines_editor.warnings()
        label = month_label(inv.month).lower()
        if self.repo.invoice(inv.month) and inv.month != self._loaded_month:
            out.insert(0, f"Există deja o factură pe {label}. Cea de acum o ÎNLOCUIEȘTE.")
        if inv.month > f"{date.today():%Y-%m}":
            out.append(f"Luna facturii, {label}, e în viitor. Verifică luna și anul.")
        known = [i for i in self.repo.invoices() if i.month not in (inv.month, self._move_from)]
        prev = next((i for i in known if i.month == previous_month(inv.month)), None)
        if prev and prev.index_end is not None and inv.lines and inv.index_start is not None \
                and abs(prev.index_end - inv.index_start) > 0.5:
            out.append(f"Indexul de început ({fmt_exact(inv.index_start)}) nu continuă factura din "
                       f"{month_label(prev.month).lower()}, care s-a oprit la {fmt_exact(prev.index_end)}.")
        if inv.injected_kwh and inv.injected_lei_effective is None:
            out.append("Ai scris kWh vânduți, dar nici prețul, nici suma primită.")
        if inv.injected_kwh is not None and inv.sell_price is not None and inv.injected_lei is not None:
            expected = inv.injected_kwh * inv.sell_price
            if abs(expected - inv.injected_lei) > 1:
                out.append(f"Suma primită ({fmt(inv.injected_lei)} lei) nu e egală cu {fmt_exact(inv.injected_kwh)} kWh × "
                           f"{fmt_exact(inv.sell_price)} = {fmt(expected)} lei.")
        return out

    def _save(self) -> None:
        self._clear_errors()
        errors = self._errors()
        if errors:
            self._show_errors(errors)
            return
        inv = self._current()
        warnings = self._warnings(inv)
        if warnings and not confirm(self, "Verifică factura",
                                    f"Factura pe {month_label(inv.month).lower()}:\n\n"
                                    + "\n\n".join(f"• {w}" for w in warnings) + "\n\nSalvez așa?"):
            return
        try:
            self.repo.save_invoice(inv)
            if self._move_from and self._move_from != inv.month:
                self.repo.delete_invoice(self._move_from)
        except sqlite3.Error as exc:
            self._show_errors([(None, f"Baza de date nu a acceptat salvarea: {exc}. Închide alte ferestre ale "
                                      "aplicației și încearcă din nou.")])
            return
        parts = []
        if inv.cost_lei is not None:
            parts.append(f"plătit {fmt(inv.cost_lei)} lei")
        if inv.injected_lei_effective is not None:
            parts.append(f"primit {fmt(inv.injected_lei_effective)} lei")
        self._saved = (inv.month, f"✓ &nbsp;<b>Am salvat factura pe {month_label(inv.month).lower()}</b>"
                       + (f": {', '.join(parts)}." if parts else "."))
        self._dirty = False
        self.refresh(select=inv.month)
        self.scroll.verticalScrollBar().setValue(0)      # ca mesajul să se vadă
        self.data_changed.emit()

    def _delete(self) -> None:
        if self._loaded_month is None:            # factură nouă, nesalvată: „Renunță”
            if not self._discard_ok():
                return
            self._dirty = False
            invoices = self.repo.invoices()
            target = self._move_from or (invoices[-1].month if invoices else None)
            if target:
                self.refresh(select=target)
            else:
                self.new_invoice()
            return
        month = self._loaded_month
        if confirm(self, "Șterge", f"Ștergi factura pe {month_label(month)}?"):
            self.repo.delete_invoice(month)
            self._dirty = False
            invoices = self.repo.invoices()
            if invoices:
                self.refresh(select=invoices[-1].month)
            else:
                self._loaded_month = None
                self.new_invoice()
                self._rebuild_list()
            self.data_changed.emit()
