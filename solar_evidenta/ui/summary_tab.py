"""Tab „Sumar”: carduri cu totaluri pe perioada aleasă (an / trimestru / lună),
tabelul pe luni al anului și graficul."""
from __future__ import annotations

from PySide6.QtCharts import (QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView,
                              QValueAxis)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QBrush, QFont, QPainter
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QSplitter, QTableWidget, QVBoxLayout, QWidget)

from ..config import CURRENCY, MONTHS_RO
from ..core.calculations import months_of_year, summarize_from_repo
from . import theme
from .common import YearCombo, fmt, num_item, text_item

HEADERS = [
    "Luna", "Produs\n(kWh)", "Din rețea\n(kWh)", "Cost\n(lei)", "Injectat\n(kWh)",
    "Primit\n(lei)", "Din panouri\n(kWh)", "Economie\n(lei)", "Consum casă\n(kWh)",
    "Sold\n(lei)", "Verificări",
]

PERIODS = [("year", "Tot anul")] + [(f"q{i}", f"Trimestrul {r}") for i, r in
                                     zip(range(1, 5), ["I", "II", "III", "IV"])] \
    + [(f"m{i:02d}", m) for i, m in enumerate(MONTHS_RO, start=1)]


def period_month_numbers(key: str) -> list[int]:
    if key == "year":
        return list(range(1, 13))
    if key.startswith("q"):
        q = int(key[1])
        return list(range(3 * q - 2, 3 * q + 1))
    return [int(key[1:])]


class Card(QFrame):
    def __init__(self, title: str, color_key: str | None = None):
        super().__init__()
        self.setObjectName("Card")
        self.color_key = color_key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("CardTitle")
        self.value = QLabel("—")
        self.value.setObjectName("CardValue")
        self.sub = QLabel("")
        self.sub.setObjectName("CardSub")
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, value: str, sub: str = "", sub_color: str | None = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        self.sub.setStyleSheet(f"color:{theme.c(sub_color)}" if sub_color else "")
        if self.color_key:
            self.setStyleSheet(f"QFrame#Card {{ border-left: 4px solid {theme.c(self.color_key)}; }}")


class SummaryTab(QWidget):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.rows = []
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- bara de sus: an + perioadă
        top = QHBoxLayout()
        top.addWidget(QLabel("An:"))
        self.year = YearCombo()
        self.year.year_changed.connect(lambda _: self.refresh())
        top.addWidget(self.year)
        top.addSpacing(16)
        top.addWidget(QLabel("Perioadă:"))
        self.period = QComboBox()
        self.period.setMinimumWidth(150)
        for key, label in PERIODS:
            self.period.addItem(label, key)
            if key in ("year", "q4"):
                self.period.insertSeparator(self.period.count())
        self.period.currentIndexChanged.connect(lambda _: self._update_period())
        top.addWidget(self.period)
        top.addSpacing(16)
        self.heading = QLabel()
        f = QFont(self.heading.font())
        f.setPointSize(f.pointSize() + 4)
        f.setBold(True)
        self.heading.setFont(f)
        top.addWidget(self.heading)
        top.addStretch()
        hint = QLabel("Click pe o lună din tabel ca s-o vezi separat")
        hint.setObjectName("Muted")
        top.addWidget(hint)
        root.addLayout(top)

        # --- carduri
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {
            "produced": Card("Produs de panouri", "produced"),
            "self": Card("Consumat direct din panouri", "produced"),
            "injected": Card("Dat în rețea", "injected"),
            "consumed": Card("Luat din rețea", "consumed"),
            "cost": Card("Cost consum din rețea", "consumed"),
            "income": Card("Primit pentru injectare", "injected"),
            "saving": Card("Economie din panouri", "produced"),
            "balance": Card("Sold la sfârșitul perioadei", "accent"),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 4, i % 4)
        root.addLayout(grid)

        # --- tabel + grafic
        split = QSplitter(Qt.Vertical)
        self.table = QTableWidget(13, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setMouseTracking(True)
        self.table.cellClicked.connect(self._row_clicked)
        split.addWidget(self.table)

        self.chart = QChart()
        self.chart.legend().setAlignment(Qt.AlignBottom)
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(4, 4, 4, 4))
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(200)
        view.setStyleSheet("background: transparent")
        split.addWidget(view)
        split.setSizes([420, 240])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.year.set_years(self.repo.years_with_data())
        year = self.year.year()
        self.rows = summarize_from_repo(self.repo, months_of_year(year))
        self._fill_table()
        self._chart()
        self._update_period()

    def _row_clicked(self, row: int, _col: int) -> None:
        key = "year" if row >= 12 else f"m{row + 1:02d}"
        current = self.period.currentData()
        # click din nou pe aceeași lună -> înapoi la tot anul
        self.period.setCurrentIndex(self.period.findData("year" if key == current else key))

    def _fill_table(self) -> None:
        for r, s in enumerate(self.rows):
            values = [s.produced_kwh, s.consumed_kwh, s.cost_lei, s.injected_kwh, s.injected_lei,
                      s.self_consumed_kwh, s.self_consumed_value_lei, s.house_consumption_kwh,
                      s.balance_lei]
            self.table.setItem(r, 0, text_item(MONTHS_RO[r]))
            for c, v in enumerate(values, start=1):
                item = num_item(v)
                if v is not None and v < 0:
                    item.setForeground(theme.qc("warn_fg"))
                self.table.setItem(r, c, item)
            if s.checks:
                check = text_item("⚠  " + "  •  ".join(s.checks))
                check.setBackground(theme.qc("warn_bg"))
                check.setForeground(theme.qc("warn_fg"))
                check.setToolTip("\n".join(f"• {x}" for x in s.checks))
            else:
                check = text_item("✓  în regulă" if s.invoice else "")
                check.setForeground(theme.qc("ok_fg"))
            self.table.setItem(r, len(HEADERS) - 1, check)

        # rând total
        def total(attr):
            vals = [getattr(s, attr) for s in self.rows if getattr(s, attr) is not None]
            return sum(vals) if vals else None

        bold = QFont(self.table.font())
        bold.setBold(True)
        self.table.setItem(12, 0, text_item("Total an"))
        for c, attr in enumerate(["produced_kwh", "consumed_kwh", "cost_lei", "injected_kwh",
                                  "injected_lei", "self_consumed_kwh", "self_consumed_value_lei",
                                  "house_consumption_kwh"], start=1):
            self.table.setItem(12, c, num_item(total(attr)))
        last = next((s.balance_lei for s in reversed(self.rows) if s.balance_lei is not None), None)
        self.table.setItem(12, 9, num_item(last))
        self.table.setItem(12, 10, text_item(""))
        for c in range(len(HEADERS)):
            item = self.table.item(12, c)
            item.setFont(bold)
            item.setBackground(QBrush(theme.qc("header")))

    def _update_period(self) -> None:
        if not self.rows:
            return
        key = self.period.currentData() or "year"
        months = period_month_numbers(key)
        rows = [self.rows[m - 1] for m in months]
        label = self.period.currentText()
        self.heading.setText(f"{label} {self.year.year()}" if key != "year" else f"Anul {self.year.year()}")

        # evidențiază lunile perioadei în tabel
        for r in range(12):
            selected = key != "year" and (r + 1) in months
            for c in range(len(HEADERS) - 1):
                item = self.table.item(r, c)
                if item:
                    item.setBackground(QBrush(theme.qc("selected_row")) if selected else QBrush())

        def total(attr):
            vals = [getattr(s, attr) for s in rows if getattr(s, attr) is not None]
            return sum(vals) if vals else None

        produced, self_kwh = total("produced_kwh"), total("self_consumed_kwh")
        injected, consumed = total("injected_kwh"), total("consumed_kwh")
        cost, income = total("cost_lei"), total("injected_lei")
        saving, house = total("self_consumed_value_lei"), total("house_consumption_kwh")
        comp = sum((s.invoice.compensation_lei or 0) for s in rows if s.invoice) or 0
        days = sum(s.production_days for s in rows)
        balance = next((s.balance_lei for s in reversed(rows) if s.balance_lei is not None), None)

        def pct(part, whole):
            return f"{part / whole * 100:.0f}% din producție" if part is not None and whole else ""

        k = self.cards
        k["produced"].set(f"{fmt(produced, 0)} kWh",
                          f"medie {fmt(produced / days, 1)} kWh/zi" if produced and days else "")
        k["self"].set(f"{fmt(self_kwh, 0)} kWh", pct(self_kwh, produced))
        k["injected"].set(f"{fmt(injected, 0)} kWh", pct(injected, produced))
        k["consumed"].set(f"{fmt(consumed, 0)} kWh",
                          f"consum total casă: {fmt(house, 0)} kWh" if house is not None else "")
        k["cost"].set(f"{fmt(cost)} {CURRENCY}")
        k["income"].set(f"{fmt(income)} {CURRENCY}",
                        f"+ compensații {fmt(comp)} {CURRENCY}" if comp else "")
        k["saving"].set(f"{fmt(saving)} {CURRENCY}", "cât ai fi plătit în plus fără panouri")
        if income is not None or cost is not None:
            net = (income or 0) + comp - (cost or 0)
            k["balance"].set(f"{fmt(balance)} {CURRENCY}",
                             f"{'+' if net >= 0 else '−'}{fmt(abs(net))} {CURRENCY} în perioadă",
                             "ok_fg" if net >= 0 else "warn_fg")
        else:
            k["balance"].set(f"{fmt(balance)} {CURRENCY}")

    def _chart(self) -> None:
        self.chart.removeAllSeries()
        for axis in self.chart.axes():
            self.chart.removeAxis(axis)
        text = theme.qc("text")
        self.chart.setTitle("kWh pe luni")
        self.chart.setTitleBrush(QBrush(text))
        self.chart.legend().setLabelColor(text)

        sets = []
        for name, attr, color in [("Produs", "produced_kwh", "produced"),
                                  ("Din rețea", "consumed_kwh", "consumed"),
                                  ("În rețea", "injected_kwh", "injected")]:
            bs = QBarSet(name)
            bs.setColor(theme.qc(color))
            bs.setBorderColor(theme.qc(color))
            for s in self.rows:
                bs.append(getattr(s, attr) or 0)
            sets.append(bs)
        series = QBarSeries()
        for bs in sets:
            series.append(bs)
        self.chart.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append([m[:3] for m in MONTHS_RO])
        ay = QValueAxis()
        ay.setLabelFormat("%d")
        for axis in (ax, ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
        self.chart.addAxis(ax, Qt.AlignBottom)
        self.chart.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
