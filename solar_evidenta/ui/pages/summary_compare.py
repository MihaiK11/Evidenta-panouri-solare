"""Sumar → „După act / după contor”: aceleași totaluri, calculate din două surse, alăturate."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QFont
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QHeaderView, QLabel, QPushButton, QStackedWidget,
                               QTableWidget, QVBoxLayout, QWidget)

from ...core.compare import compare, MonthRow, Totals
from ...core.format import fmt, month_label, signed
from .. import theme
from ..widgets import num_item, text_item

ROWS = [("ENERGIE (kWh)", None, ""),
        ("Produs de panouri", "produced", "Din aplicația Solarman, la fel în toate coloanele."),
        ("Dat în rețea", "exported", "Act: kWh plătiți + reținuți. Contor: creșterea la 2.8.0."),
        ("Folosit direct de casă", "direct", "Produs − dat în rețea."),
        ("Cumpărat din rețea", "bought", "Factura sau, dacă e citit, contorul 1.8.0."),
        ("Consum total casă", "house", "Folosit direct + cumpărat."),
        ("BANI (lei)", None, ""),
        ("+ Primit pe vânzare", "income", "Act: suma primită. Contor: cât s-ar fi primit pentru toți kWh de pe contor, "
                                          "la prețul de pe act."),
        ("+ Economisit", "saving", "Folosit direct × prețul de cumpărare."),
        ("= Câștig din panouri", "benefit", "Primit + economisit."),
        ("− Plătit la factură", "cost", "Suma de pe factură, aceeași în ambele."),
        ("= Ieșim în plus", "gain", "Câștig din panouri − plătit.")]
BOLD = ("benefit", "gain")
# coloanele sumarelor pe luni
COLS = [("Produs de\npanouri", "produced"), ("Dat în\nrețea", "exported"), ("Folosit\ndirect", "direct"),
        ("Cumpărat\ndin rețea", "bought"), ("+ Primit\n(lei)", "income"), ("+ Economisit\n(lei)", "saving"),
        ("− Plătit\n(lei)", "cost"), ("= Ieșim în\nplus (lei)", "gain")]
VIEWS = [("Totaluri", ""),
         ("Sumar după act", "Energia dată în rețea și banii sunt cei de pe actul FEE-Nord."),
         ("Sumar după contor și aplicație", "Energia dată în rețea e cea de pe contor (2.8.0), producția e din "
                                            "aplicație. „Primit” = cât s-ar fi primit pentru toți kWh de pe contor."),
         ("Diferența", "Contor și aplicație − act. Cu plus: contorul arată mai mult decât actul.")]


def _table(cols: int) -> QTableWidget:
    t = QTableWidget(0, cols)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(24)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionMode(QTableWidget.NoSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
    return t


class CompareView(QWidget):
    open_meter = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(6)
        top = QHBoxLayout()
        self.head = QLabel()
        self.head.setTextFormat(Qt.RichText)
        self.head.setWordWrap(True)
        top.addWidget(self.head, 1)
        self.button = QPushButton("Deschide pagina Contor")
        self.button.clicked.connect(self.open_meter)
        top.addWidget(self.button, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.bar = QWidget()
        bar = QHBoxLayout(self.bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.views = QButtonGroup(self)
        for i, (name, _tip) in enumerate(VIEWS):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setProperty("segment", True)
            self.views.addButton(b, i)
            bar.addWidget(b)
        self.views.button(0).setChecked(True)
        self._wanted = 0                 # ce a ales omul
        self.views.idClicked.connect(self._choose)
        self.about = QLabel()
        self.about.setObjectName("Muted")
        self.about.setWordWrap(True)
        bar.addWidget(self.about, 1)
        lay.addWidget(self.bar)
        self.stack = QStackedWidget()
        first = QWidget()
        tables = QHBoxLayout(first)
        tables.setContentsMargins(0, 0, 0, 0)
        self.totals = _table(4)
        self.totals.setHorizontalHeaderLabels(["Total", "După act", "După contor\nși aplicație",
                                               "Diferența"])
        self.months = _table(5)
        self.months.setHorizontalHeaderLabels(["Dat în rețea\n(kWh)", "Act", "Contor", "Lipsește\nde pe act",
                                               "≈ lei"])
        tables.addWidget(self.totals, 6)
        tables.addWidget(self.months, 5)
        self.stack.addWidget(first)
        self.monthly = _table(len(COLS) + 1)
        self.monthly.setHorizontalHeaderLabels(["Luna"] + [c[0] for c in COLS])
        self.stack.addWidget(self.monthly)
        lay.addWidget(self.stack, 1)

    def _choose(self, view: int) -> None:
        self._wanted = view
        self._show(view)

    def _show(self, view: int) -> None:
        """0 = totaluri; 1, 2, 3 = același sumar pe luni: după act, după contor și aplicație, diferența."""
        self.stack.setCurrentIndex(min(view, 1))
        self.about.setText(VIEWS[view][1])
        if view < 1:
            return
        c, t, bold = self.result, self.monthly, QFont(self.monthly.font())
        bold.setBold(True)
        rows = (c.act_rows, c.meter_rows,
                [MonthRow(m.month, m.meter.minus(m.act), m.estimated) for m in c.months])[view - 1]
        whole = Totals()
        for x in rows:
            whole.add(x.totals)
        t.setRowCount(len(rows) + 1)
        for r, x in enumerate([*rows, MonthRow("", whole)]):
            total = r == len(rows)
            name = "Total" if total else month_label(x.month)
            if view > 1 and x.estimated:
                name = f"~ {name}"
            items, values = [text_item(name)], x.totals
            for _title, attr in COLS:
                v = round(getattr(values, attr), 2)
                item = num_item(v)
                if (view == 3 or attr == "gain") and v:
                    item.setText(signed(v))
                if attr == "direct" and v < 0 and view != 3:
                    item.setForeground(theme.qc("warn_fg"))
                    item.setToolTip("Cu minus: s-a vândut mai mult decât s-a produs. Actul nu se încheie exact la "
                                    "capăt de lună sau lipsesc zile de producție.")
                if attr == "direct" and (x.note or x.unknown):
                    item.setText(("nu se știe" if x.unknown else item.text()) + " *")
                    item.setToolTip(x.note or "Lipsesc datele de producție pe zile.")
                if attr == "gain":
                    item.setForeground(theme.qc("ok_fg" if v >= 0 else "warn_fg"))
                items.append(item)
            for col, item in enumerate(items):
                if total or COLS[col - 1][1] == "gain" and col:
                    item.setFont(bold)
                if total:
                    item.setBackground(QBrush(theme.qc("header")))
                t.setItem(r, col, item)

    def set_rows(self, rows) -> None:
        c = self.result = compare(rows)
        has, some = bool(c.months), bool(c.act_rows or c.meter_rows)
        self.stack.setVisible(some)
        self.bar.setVisible(some)
        self.button.setVisible(not has)
        self.layout().setAlignment(Qt.Alignment() if some else Qt.AlignTop)
        for i, ready in enumerate((has, bool(c.act_rows), bool(c.meter_rows), has)):
            self.views.button(i).setEnabled(ready)
        # dacă ce era ales nu se poate arăta, trecem la ce există și revenim când se poate
        wanted = self._wanted if self.views.button(self._wanted).isEnabled() else next(
            (i for i in (1, 2) if self.views.button(i).isEnabled()), 0)
        self.views.button(wanted).setChecked(True)
        if not has:
            self.head.setText("<b>Contorul și actul nu se pot compara aici.</b> Pentru perioada asta lipsesc citirile de "
                              "pe contor (2.8.0) sau kWh de pe act." + (" Mai jos e ce se știe." if some else ""))
            if some:
                self._show(wanted)
            return
        kwh = c.meter.exported - c.act.exported
        n = len(c.months)
        text = f"Se compară {'o lună' if n == 1 else f'{n} luni'} cu act și contor. "
        if abs(kwh) < 0.5:
            text += "Actele și contorul se potrivesc."
        elif kwh > 0:
            text += (f"<b style='color:{theme.c('warn_fg')}'>Contorul arată cu {fmt(kwh, 0)} kWh mai mult decât "
                     "actele</b>: ori lipsesc din aplicație, ori nu au fost plătiți.")
        else:
            text += f"Actele arată cu {fmt(-kwh, 0)} kWh mai mult decât contorul."
        def names(months):
            return ", ".join(month_label(m).lower() for m in months[:6]) + ("…" if len(months) > 6 else "")
        notes = []
        if c.skipped:
            notes.append(f"Fără citiri 2.8.0: {names(c.skipped)}.")
        if c.no_act:
            notes.append(f"Lipsesc kWh de pe act: {names(c.no_act)}.")
        if any(m.estimated for m in c.months):
            notes.append("~ = lună estimată între două citiri (totalul dintre ele e exact).")
        if notes:
            text += f"<br><span style='color:{theme.c('muted')}'>{' '.join(notes)}</span>"
        self.head.setText(text)
        self._fill_totals(c)
        self._fill_months(c)
        self._show(wanted)

    def _fill_totals(self, c) -> None:
        t, bold = self.totals, QFont(self.totals.font())
        bold.setBold(True)
        lines = [(name, tip, attr is None or attr in BOLD,
                  None if attr is None else (getattr(c.act, attr), getattr(c.meter, attr)))
                 for name, attr, tip in ROWS]
        if abs(c.unpaid_kwh) >= 0.5:
            what = "Dat, dar neplătit" if c.unpaid_kwh > 0 else "Pe act în plus"
            lines += [
                (f"{what}: {fmt(abs(c.unpaid_kwh), 0)} kWh",
                 "Cât arată contorul în plus față de acte, în lei la prețul de pe actul fiecărei luni.", False,
                 (None, c.unpaid_lei)),
                ("= Cu banii primiți real",
                 "Ieșim în plus după contor, fără banii neprimiți. Așa calculează cardul mare din Sumar "
                 "(acolo intră toate lunile din perioadă, nu doar cele comparate).", True, (None, c.used.gain))]
        t.setRowCount(len(lines))
        for r, (name, tip, strong, values) in enumerate(lines):
            items = [text_item(name)]
            if values is None:
                items += [text_item("") for _ in range(3)]
            else:
                a, m = values
                items += [num_item(a), num_item(m)]
                items.append(text_item("" if a is None else "0" if abs(m - a) < 0.005 else signed(m - a)))
                items[3].setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                items[3].setForeground(theme.qc("muted"))
            for col, item in enumerate(items):
                item.setToolTip(tip)
                if strong:
                    item.setFont(bold)
                if values is None:
                    item.setBackground(QBrush(theme.qc("header")))
                t.setItem(r, col, item)

    def _fill_months(self, c) -> None:
        t, bold = self.months, QFont(self.months.font())
        bold.setBold(True)
        t.setRowCount(len(c.months) + 1)
        lei = [m.lei for m in c.months if m.lei is not None]
        rows = [(month_label(m.month), m.act_kwh, m.meter_kwh, m.kwh, m.lei, m.estimated) for m in c.months]
        rows.append(("Total", c.act.exported, c.meter.exported, c.meter.exported - c.act.exported,
                     sum(lei) if lei else None, False))
        for r, (name, a, m, d, money, estimated) in enumerate(rows):
            items = [text_item(name), num_item(a, 0), num_item(m, 0), num_item(d, 0), num_item(money, 0)]
            if estimated:
                items[2].setText("~ " + items[2].text())
            if r < len(c.months) and d > max(20, a * 0.05):          # sub 5% poate fi doar altă zi de citire
                for item in items[3:]:
                    item.setBackground(theme.qc("diff_bg"))
            for col, item in enumerate(items):
                if r == len(c.months):
                    item.setFont(bold)
                    item.setBackground(QBrush(theme.qc("header")))
                t.setItem(r, col, item)
