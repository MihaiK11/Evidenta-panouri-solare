"""Pagina „Venit și cheltuieli”: fiecare sumă separat, pe orice perioadă.

* sus: perioada (anul acesta, ultimele 12 luni, un an, toată, sau de la – până la) și gruparea
* carduri: click pe unul = tabelul și graficul arată doar suma aceea, cu detaliile ei
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, Qt, Signal
from PySide6.QtGui import QBrush, QFont, QPainter
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLabel, QSplitter, QTableWidget,
                               QVBoxLayout, QWidget)

from ...config import MONTHS_RO
from ...core.calculations import summarize_from_repo
from ...core.format import fmt, month_label
from ...core.periods import group, Group, month_range, shift
from .. import theme
from ..dialogs.adjustments import AdjustmentsDialog, STAR_HINT
from ..widgets import Card, MonthPicker, num_item, PageHeader, text_item

# cheie -> (nume, atribut, culoare, explicație)
MEASURES = {
    "income": ("Venit", "income_lei", "injected",
               "Banii primiți de la FEE-Nord pe energia vândută, plus compensațiile, dacă sunt."),
    "cost": ("Cheltuit", "cost_lei", "consumed", "Banii plătiți la factură pe energia luată din rețea."),
    "cash": ("Rămâne în mână", "cash_net_lei", "accent", "Venit − cheltuit. Doar bani reali."),
    "saving": ("Economisit", "self_consumed_value_lei", "produced",
               "Cât ați fi plătit pe energia din panouri folosită direct de casă. Nu sunt bani primiți."),
    "benefit": ("Câștig din panouri", "benefit_lei", "injected",
                "Venit + economisit: cu cât stați mai bine decât dacă nu aveați panouri."),
    "gain": ("Ieșim în plus", "gain_lei", "injected", "Venit + economisit − cheltuit."),
}
# coloanele tabelului: (titlu, funcție(grup) -> valoare, zecimale); „Σ” = se adună în timp
T = Group.total
TABLES = {
    "all": [({"cash": "Rămâne\nîn mână", "benefit": "Câștig din\npanouri", "gain": "Ieșim\nîn plus"}.get(k, MEASURES[k][0]) + ("" if k in ("cash", "benefit", "gain") else "\n(lei)"), lambda g, a=MEASURES[k][1]: T(g, a), 2) for k in MEASURES],
    "income": [("Vândut\n(kWh)", lambda g: T(g, "injected_kwh"), 0),
               ("Preț mediu\n(lei/kWh)", lambda g: g.price("injected_lei", "injected_kwh"), 2),
               ("Primit pe\nvânzare (lei)", lambda g: T(g, "injected_lei"), 2),
               ("Compensații\n(lei)", lambda g: g.compensation_lei or None, 2),
               ("Venit\n(lei)", lambda g: T(g, "income_lei"), 2)],
    "cost": [("Cumpărat\n(kWh)", lambda g: T(g, "consumed_kwh"), 0),
             ("Tarif mediu\n(lei/kWh)", lambda g: g.price("cost_lei", "consumed_kwh"), 2),
             ("Cheltuit\n(lei)", lambda g: T(g, "cost_lei"), 2)],
    "cash": [("Venit\n(lei)", lambda g: T(g, "income_lei"), 2), ("Cheltuit\n(lei)", lambda g: T(g, "cost_lei"), 2),
             ("Rămâne\nîn mână (lei)", lambda g: T(g, "cash_net_lei"), 2)],
    "saving": [("Produs\n(kWh)", lambda g: T(g, "produced_kwh"), 0),
               ("Folosit direct\nde casă (kWh)", lambda g: T(g, "self_consumed_kwh"), 0),
               ("Economisit\n(lei)", lambda g: T(g, "self_consumed_value_lei"), 2)],
    "benefit": [("Venit\n(lei)", lambda g: T(g, "income_lei"), 2),
                ("Economisit\n(lei)", lambda g: T(g, "self_consumed_value_lei"), 2),
                ("Câștig din\npanouri (lei)", lambda g: T(g, "benefit_lei"), 2)],
    "gain": [("Venit\n(lei)", lambda g: T(g, "income_lei"), 2),
             ("Economisit\n(lei)", lambda g: T(g, "self_consumed_value_lei"), 2),
             ("Cheltuit\n(lei)", lambda g: T(g, "cost_lei"), 2),
             ("Ieșim în plus\n(lei)", lambda g: T(g, "gain_lei"), 2)],
}
for _key in MEASURES:      # suma opțiunii alese, adunată rând cu rând
    TABLES[_key].append(("Σ Adunat\npână aici (lei)", None, 2))


class MeasureCard(Card):
    clicked = Signal(str)

    def __init__(self, key: str):
        name, _attr, color, help_ = MEASURES[key]
        super().__init__(name, color)
        self.key = key
        self.setToolTip(help_ + "\nClick: arată doar asta. Încă un click: arată tot.")
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)

    def set_selected(self, on: bool) -> None:
        extra = (f"background: {theme.c('selected_row')}; border: 1px solid {theme.c('accent')};" if on else "")
        self.setStyleSheet(f"QFrame#Card {{ {extra} border-left: 4px solid {theme.c(self.color_key)}; }}")


class MoneyTab(QWidget):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.shown = "all"
        self._filling = False
        root = QVBoxLayout(self)
        root.setSpacing(10)

        root.addWidget(PageHeader("Venit și cheltuieli", "Fiecare sumă separat, pe orice perioadă"))
        top = QHBoxLayout()
        top.addWidget(QLabel("Perioada:"))
        self.preset = QComboBox()
        self.preset.setMinimumWidth(190)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        top.addWidget(self.preset)
        top.addSpacing(12)
        top.addWidget(QLabel("de la"))
        self.start, self.end = MonthPicker(), MonthPicker()
        top.addWidget(self.start)
        top.addWidget(QLabel("până la"))
        top.addWidget(self.end)
        self.start.changed.connect(lambda _: self._dates_changed(self.start))
        self.end.changed.connect(lambda _: self._dates_changed(self.end))
        top.addSpacing(12)
        top.addWidget(QLabel("Grupat:"))
        self.by = QComboBox()
        for label, key in (("pe luni", "month"), ("pe trimestre", "quarter"), ("pe ani", "year")):
            self.by.addItem(label, key)
        self.by.currentIndexChanged.connect(lambda _: self._show())
        top.addWidget(self.by)
        top.addStretch()
        root.addLayout(top)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.cards = {k: MeasureCard(k) for k in MEASURES}
        for card in self.cards.values():
            card.clicked.connect(self._pick)
            cards.addWidget(card)
        root.addLayout(cards)
        self.hint = QLabel()
        self.hint.setTextFormat(Qt.RichText)
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.cellClicked.connect(self._cell_clicked)
        split.addWidget(self.table)
        self.chart = QChart()
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(0, 0, 0, 0))
        self.chart.legend().setAlignment(Qt.AlignBottom)
        # axele se fac o singură dată: cele scoase din grafic ar rămâne desenate dedesubt
        self.ax, self.ay = QBarCategoryAxis(), QValueAxis()
        self.ay.setLabelFormat("%d")
        self.ax.setTruncateLabels(False)
        self.chart.addAxis(self.ax, Qt.AlignBottom)
        self.chart.addAxis(self.ay, Qt.AlignLeft)
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setStyleSheet("background: transparent")
        view.setMinimumWidth(380)
        split.addWidget(view)
        split.setSizes([700, 560])
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

    # --- perioada ------------------------------------------------------------------
    def refresh(self) -> None:
        """Reface lista de ani și cifrele, păstrând perioada aleasă."""
        years = self.repo.years_with_data()
        chosen = self.preset.currentData() if self.preset.count() else "year"
        self._filling = True
        self.preset.clear()
        for label, key in [("Anul acesta", "year"), ("Ultimele 12 luni", "last12"), ("Toată perioada", "all")] \
                + [(f"Anul {y}", str(y)) for y in sorted(years, reverse=True) if y != date.today().year] \
                + [("Aleg eu (de la – până la)", "custom")]:
            self.preset.addItem(label, key)
        self.preset.setCurrentIndex(max(0, self.preset.findData(chosen)))
        for p in (self.start, self.end):
            p.set_years(years)
        self._filling = False
        self._preset_changed()

    def _preset_changed(self, *_args) -> None:
        if self._filling:
            return
        key, now = self.preset.currentData(), f"{date.today():%Y-%m}"
        if key != "custom":
            start, end = {"year": (f"{now[:4]}-01", now), "last12": (shift(now, -11), now),
                          "all": (self.repo.first_month() or now, now)}.get(key) or (f"{key}-01", f"{key}-12")
            self._filling = True
            self.start.setValue(start)
            self.end.setValue(end)
            self._filling = False
        self._load()

    def _dates_changed(self, changed: MonthPicker) -> None:
        if self._filling:
            return
        self._filling = True
        if self.start.value() > self.end.value():       # capătul celălalt vine după cel schimbat
            (self.end if changed is self.start else self.start).setValue(changed.value())
        self.preset.setCurrentIndex(self.preset.findData("custom"))
        self._filling = False
        self._load()

    def _load(self) -> None:
        rows = summarize_from_repo(self.repo, month_range(self.start.value(), self.end.value()))
        attrs = [m[1] for m in MEASURES.values()] + ["produced_kwh"]
        self.rows = [s for s in rows if any(getattr(s, a) is not None for a in attrs)]
        self._show()

    # --- ce se arată ------------------------------------------------------------------
    def _pick(self, key: str) -> None:
        self.shown = "all" if key == self.shown else key
        self._show()

    def _show(self) -> None:
        whole = Group("Total", "Total", self.rows)
        with_bill = sum(s.invoice is not None for s in self.rows)
        for key, card in self.cards.items():
            v = whole.total(MEASURES[key][1])
            sign = ("+" if v >= 0 else "−") if v is not None and key in ("cash", "gain") else ""
            n = sum(getattr(s, MEASURES[key][1]) is not None for s in self.rows)
            card.set(f"{sign}{fmt(abs(v))} lei" if v is not None else "—",
                     f"în medie {fmt(v / n, 0)} lei pe lună" if v is not None and n else "")
            card.set_selected(key == self.shown)

        a, b = self.start.value(), self.end.value()
        period = f"{MONTHS_RO[int(a[5:]) - 1].lower()} {a[:4]} – {MONTHS_RO[int(b[5:]) - 1].lower()} {b[:4]}"
        text = (f"<b>{period}</b> · toate sumele. Apasă pe un card ca să vezi doar suma aceea, cu detalii."
                if self.shown == "all" else
                f"<b>{period} · {MEASURES[self.shown][0]}</b>: {MEASURES[self.shown][3]} "
                "<span>Apasă din nou pe card ca să vezi tot.</span>")
        no_bill = len(self.rows) - with_bill
        if no_bill:
            text += (f"<br><span style='color:{theme.c('warn_fg')}'>⚠ "
                     + ("O lună nu are" if no_bill == 1 else f"{no_bill} luni nu au")
                     + " factura introdusă, deci sumele sunt incomplete.</span>")
        if self.shown in ("all", "saving", "benefit", "gain") and any(s.self_note for s in self.rows):
            text += (f"<br><span style='color:{theme.c('muted')}'>{STAR_HINT}.</span>")
        self.hint.setText(text)
        groups = self.groups = group(self.rows, self.by.currentData())
        self._fill_table(groups, whole)
        self._fill_chart(groups)

    def _cell_clicked(self, row: int, col: int) -> None:
        item = self.table.item(row, col)
        if item and item.text().endswith("*"):
            AdjustmentsDialog(self.groups[row].rows, self).exec()

    def _fill_table(self, groups: list[Group], whole: Group) -> None:
        cols = TABLES[self.shown]
        t = self.table
        t.clearContents()
        t.setColumnCount(len(cols) + 1)
        t.setHorizontalHeaderLabels(["Perioada"] + [c[0] for c in cols])
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        t.setRowCount(len(groups) + 1 if groups else 0)
        if not groups:
            return
        bold = QFont(t.font())
        bold.setBold(True)
        running = None               # gol până la prima lună cu cifre
        attr = MEASURES[self.shown][1] if self.shown != "all" else None
        for r, g in enumerate(groups + [whole]):
            total = r == len(groups)
            first = text_item(g.label)
            items = [first]
            now = g.total(attr) if attr and not total else None
            if now is not None:
                running = (running or 0) + now
            for title, value, decimals in cols:
                v = running if value is None else value(g)
                item = num_item(v, decimals)
                signed = title.startswith(("Rămâne", "Ieșim")) or (value is None and self.shown in ("cash", "gain"))
                if v is not None and (signed or v < 0):
                    item.setForeground(theme.qc("ok_fg" if v >= 0 else "warn_fg"))
                items.append(item)
            notes = [f"{month_label(s.month)}: {s.self_note}" for s in g.rows if s.self_note]
            for c, item in enumerate(items):
                if notes and not total and c and ("Folosit" in cols[c - 1][0] or "Economisit" in cols[c - 1][0]):
                    item.setToolTip("\n".join(notes) + "\n\nClick ca să vezi de ce.")
                    item.setText((item.text() or "nu se știe") + " *")
                if total:
                    item.setFont(bold)
                    item.setBackground(QBrush(theme.qc("header")))
                t.setItem(r, c, item)

    def _fill_chart(self, groups: list[Group]) -> None:
        self.chart.removeAllSeries()
        ax, ay = self.ax, self.ay
        ax.clear()
        if not groups:
            self.chart.setTitle("")
            return
        keys = ["income", "cost"] if self.shown == "all" else [self.shown]
        series, values = QBarSeries(), [0.0]
        for key in keys:
            name, attr, color, _h = MEASURES[key]
            bars = QBarSet(name)
            data = [g.total(attr) or 0 for g in groups]
            bars.append(data)
            bars.setColor(theme.qc(color))
            bars.setBorderColor(theme.qc(color))
            series.append(bars)
            values += data
        series.setBarWidth(0.75)
        self.chart.addSeries(series)
        ax.append([g.short for g in groups])
        ax.setLabelsAngle(-90 if len(groups) > 8 else 0)
        font = QFont(self.font())
        font.setPointSize(9 if len(groups) <= 14 else 7 if len(groups) <= 36 else 5)   # altfel apare „…”
        ax.setLabelsFont(font)
        lo, hi = min(values), max(values)
        pad = (hi - lo) * 0.08 or 100
        ay.setRange(lo - (pad if lo < 0 else 0), hi + (pad if hi > 0 else 0))
        ay.setTickCount(5)
        ay.applyNiceNumbers()
        text = theme.qc("text")
        for axis in (ax, ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
            series.attachAxis(axis)
        self.chart.legend().setLabelColor(text)
        self.chart.setTitle(" și ".join(MEASURES[k][0] if i == 0 else MEASURES[k][0].lower()
                                        for i, k in enumerate(keys)) + " (lei)")
        self.chart.setTitleBrush(QBrush(text))
