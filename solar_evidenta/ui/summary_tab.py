"""Tab „Sumar”: carduri cu totaluri pe perioada aleasă (an / trimestru / lună),
tabelul pe luni al anului și graficul."""
from __future__ import annotations

from PySide6.QtCharts import (QBarCategoryAxis, QBarSet, QChart, QChartView, QStackedBarSeries,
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
    "Luna", "Produs\n(kWh)", "Din panouri\n(kWh)", "În rețea\n(kWh)", "Din rețea\n(kWh)",
    "Primit\n(lei)", "Economie\n(lei)", "Plătit\n(lei)", "Ieșim în plus\n(lei)",
    "Sold\n(lei)", "Verificări",
]
COL_GAIN = 8
ATTRS = ["produced_kwh", "self_consumed_kwh", "injected_kwh", "consumed_kwh",
         "income_lei", "self_consumed_value_lei", "cost_lei", "gain_lei"]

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


class GainPanel(QFrame):
    """Rezultatul principal: Primit + Economie − Plătit = Ieșim în plus."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        self.title = QLabel("Ieșim în plus")
        self.title.setObjectName("CardTitle")
        self.value = QLabel("—")
        f = QFont(self.value.font())
        f.setPointSize(f.pointSize() + 12)
        f.setBold(True)
        self.value.setFont(f)
        lay.addWidget(self.title)
        lay.addWidget(self.value)

        self.lines = QGridLayout()
        self.lines.setHorizontalSpacing(16)
        self.lines.setVerticalSpacing(2)
        self.rows: dict[str, tuple[QLabel, QLabel]] = {}
        for i, (key, text) in enumerate([
            ("income", "+ Primit de la FEE-Nord pentru energia dată în rețea"),
            ("comp", "+ Compensații de la stat"),
            ("saving", "+ Economie: energie din panouri folosită direct în casă"),
            ("cost", "− Plătit pentru energia luată din rețea"),
        ]):
            name, val = QLabel(text), QLabel("—")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.lines.addWidget(name, i, 0)
            self.lines.addWidget(val, i, 1)
            self.rows[key] = (name, val)
        lay.addLayout(self.lines)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setObjectName("Muted")
        lay.addWidget(line)
        self.cash = QLabel()
        self.cash.setObjectName("Muted")
        self.cash.setWordWrap(True)
        lay.addWidget(self.cash)
        lay.addStretch()

    def set(self, period: str, income, comp, saving, cost, partial: bool) -> None:
        self.title.setText(f"Cât ieșim în plus — {period}")
        if income is None and cost is None:
            self.value.setText("—")
            self.value.setStyleSheet("")
        else:
            gain = (income or 0) + (comp or 0) + (saving or 0) - (cost or 0)
            color = theme.c("ok_fg") if gain >= 0 else theme.c("warn_fg")
            self.value.setText(f"{'+' if gain >= 0 else '−'}{fmt(abs(gain))} {CURRENCY}")
            self.value.setStyleSheet(f"color:{color}")
        for key, v in (("income", income), ("comp", comp), ("saving", saving), ("cost", cost)):
            name, val = self.rows[key]
            visible = key != "comp" or bool(comp)
            name.setVisible(visible)
            val.setVisible(visible)
            val.setText(f"{fmt(v)} {CURRENCY}" if v is not None else "—")
        cash = (income or 0) + (comp or 0) - (cost or 0)
        note = (f"Doar bani reali (primit − plătit, fără economie): "
                f"<b>{'+' if cash >= 0 else '−'}{fmt(abs(cash))} {CURRENCY}</b>")
        if partial:
            note += "<br>⚠ Unele luni din perioadă nu au factura introdusă."
        self.cash.setText(note)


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

        # --- „Ieșim în plus” (rezultatul principal) + carduri cu energia
        row = QHBoxLayout()
        row.setSpacing(10)
        self.gain = GainPanel()
        row.addWidget(self.gain, 5)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {
            "produced": Card("Produs de panouri", "produced"),
            "self": Card("Consumat direct din panouri", "produced"),
            "injected": Card("Dat în rețea (vândut)", "injected"),
            "consumed": Card("Luat din rețea (cumpărat)", "consumed"),
            "house": Card("Consum total casă", "consumed"),
            "balance": Card("Sold la sfârșitul perioadei", "accent"),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        row.addLayout(grid, 7)
        root.addLayout(row)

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
            values = [getattr(s, a) for a in ATTRS] + [s.balance_lei]
            self.table.setItem(r, 0, text_item(MONTHS_RO[r]))
            for c, v in enumerate(values, start=1):
                item = num_item(v)
                if c == COL_GAIN and v is not None:
                    item.setForeground(theme.qc("ok_fg" if v >= 0 else "warn_fg"))
                    f = QFont(self.table.font())
                    f.setBold(True)
                    item.setFont(f)
                elif v is not None and v < 0:
                    item.setForeground(theme.qc("warn_fg"))
                if c == 1 and s.produced_source == "contor aplicație":
                    item.setToolTip("Din contorul total al aplicației (nu sunt date pe zile)")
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

        bold = QFont(self.table.font())
        bold.setBold(True)
        self.table.setItem(12, 0, text_item("Total an"))
        for c, attr in enumerate(ATTRS, start=1):
            vals = [getattr(s, attr) for s in self.rows if getattr(s, attr) is not None]
            item = num_item(sum(vals) if vals else None)
            if c == COL_GAIN and vals:
                item.setForeground(theme.qc("ok_fg" if sum(vals) >= 0 else "warn_fg"))
            self.table.setItem(12, c, item)
        last = next((s.balance_lei for s in reversed(self.rows) if s.balance_lei is not None), None)
        self.table.setItem(12, len(HEADERS) - 2, num_item(last))
        self.table.setItem(12, len(HEADERS) - 1, text_item(""))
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
        period = f"{label} {self.year.year()}" if key != "year" else f"anul {self.year.year()}"
        self.heading.setText(period[0].upper() + period[1:])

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
        cost, saving, house = total("cost_lei"), total("self_consumed_value_lei"), total("house_consumption_kwh")
        income = total("injected_lei")
        comp = sum((s.invoice.compensation_lei or 0) for s in rows if s.invoice) or 0
        days = sum(s.production_days for s in rows)
        balance = next((s.balance_lei for s in reversed(rows) if s.balance_lei is not None), None)
        partial = any(s.invoice is None and (s.produced_kwh or s.meter_deltas) for s in rows) \
            and any(s.invoice for s in rows)
        self.gain.set(period, income, comp, saving, cost, partial)

        def pct(part, whole):
            return f"{part / whole * 100:.0f}% din producție" if part is not None and whole else ""

        k = self.cards
        k["produced"].set(f"{fmt(produced, 0)} kWh",
                          f"medie {fmt(produced / days, 1)} kWh/zi" if produced and days else "")
        k["self"].set(f"{fmt(self_kwh, 0)} kWh", pct(self_kwh, produced))
        k["injected"].set(f"{fmt(injected, 0)} kWh", pct(injected, produced))
        k["consumed"].set(f"{fmt(consumed, 0)} kWh")
        k["house"].set(f"{fmt(house, 0)} kWh",
                       f"{house and self_kwh and self_kwh / house * 100:.0f}% acoperit de panouri"
                       if house and self_kwh else "")
        k["balance"].set(f"{fmt(balance)} {CURRENCY}")

    def _chart(self) -> None:
        self.chart.removeAllSeries()
        for axis in self.chart.axes():
            self.chart.removeAxis(axis)
        text = theme.qc("text")
        self.chart.setTitle("Cât ieșim în plus pe luni (lei)")
        self.chart.setTitleBrush(QBrush(text))
        self.chart.legend().setLabelColor(text)

        plus, minus = QBarSet("În plus"), QBarSet("În minus")
        plus.setColor(theme.qc("ok_fg"))
        plus.setBorderColor(theme.qc("ok_fg"))
        minus.setColor(theme.qc("warn_fg"))
        minus.setBorderColor(theme.qc("warn_fg"))
        values = [s.gain_lei or 0 for s in self.rows]
        for v in values:
            plus.append(max(v, 0))
            minus.append(min(v, 0))
        series = QStackedBarSeries()
        series.append(plus)
        series.append(minus)
        self.chart.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append([m[:3] for m in MONTHS_RO])
        ay = QValueAxis()
        ay.setLabelFormat("%d")
        lo, hi = min(values + [0]), max(values + [0])
        pad = (hi - lo) * 0.1 or 100
        ay.setRange(lo - (pad if lo < 0 else 0), hi + pad)
        ay.applyNiceNumbers()
        for axis in (ax, ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
        self.chart.addAxis(ax, Qt.AlignBottom)
        self.chart.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
