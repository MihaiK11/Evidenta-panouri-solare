"""Tab „Sumar”: tabelul pe luni al anului + grafic + totaluri + verificări."""
from __future__ import annotations

from PySide6.QtCharts import (QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView,
                              QValueAxis)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QSplitter, QTableWidget, QVBoxLayout, QWidget)

from ..config import CURRENCY, MONTHS_RO
from ..core.calculations import months_of_year, summarize_from_repo
from .common import WARN_BG, MonthPicker, fmt, num_item, text_item

HEADERS = [
    "Luna", "Produs\n(kWh)", "Din rețea\n(kWh)", "Cost\n(lei)", "Injectat\n(kWh)",
    "Primit\n(lei)", "Din panouri\n(kWh)", "Economie\n(lei)", "Consum casă\n(kWh)",
    "Sold\n(lei)", "Verificări",
]


class SummaryTab(QWidget):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Anul:"))
        self.year = MonthPicker(with_month=False)
        self.year.changed.connect(lambda _: self.refresh())
        top.addWidget(self.year)
        top.addStretch()
        root.addLayout(top)

        totals = QGroupBox("Total an")
        grid = QGridLayout(totals)
        self.total_labels: dict[str, QLabel] = {}
        for i, (key, title) in enumerate([
            ("produced", "Produs de panouri"), ("consumed", "Luat din rețea"),
            ("injected", "Dat în rețea"), ("self", "Consumat direct din panouri"),
            ("cost", "Cost consum"), ("income", "Primit pentru injectare"),
            ("saving", "Economie din panouri"), ("balance", "Sold curent"),
        ]):
            label = QLabel("—")
            label.setStyleSheet("font-size:15px;font-weight:600")
            grid.addWidget(QLabel(title), (i // 4) * 2, i % 4)
            grid.addWidget(label, (i // 4) * 2 + 1, i % 4)
            self.total_labels[key] = label
        root.addWidget(totals)

        split = QSplitter(Qt.Vertical)
        self.table = QTableWidget(12, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        split.addWidget(self.table)

        self.chart = QChart()
        self.chart.setTitle("Producție vs. consum din rețea (kWh)")
        self.chart.legend().setAlignment(Qt.AlignBottom)
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(220)
        split.addWidget(view)
        split.setSizes([380, 260])
        root.addWidget(split, 1)

    def refresh(self) -> None:
        year = self.year.year.value()
        rows = summarize_from_repo(self.repo, months_of_year(year))
        for r, s in enumerate(rows):
            values = [s.produced_kwh, s.consumed_kwh, s.cost_lei, s.injected_kwh, s.injected_lei,
                      s.self_consumed_kwh, s.self_consumed_value_lei, s.house_consumption_kwh,
                      s.balance_lei]
            self.table.setItem(r, 0, text_item(MONTHS_RO[r]))
            for c, v in enumerate(values, start=1):
                self.table.setItem(r, c, num_item(v))
            check = text_item(" • ".join(s.checks) if s.checks else "✓" if s.invoice else "")
            if s.checks:
                check.setBackground(WARN_BG)
                check.setToolTip("\n".join(s.checks))
            self.table.setItem(r, len(HEADERS) - 1, check)

        def total(attr):
            vals = [getattr(s, attr) for s in rows if getattr(s, attr) is not None]
            return sum(vals) if vals else None

        t = self.total_labels
        t["produced"].setText(f"{fmt(total('produced_kwh'), 0)} kWh")
        t["consumed"].setText(f"{fmt(total('consumed_kwh'), 0)} kWh")
        t["injected"].setText(f"{fmt(total('injected_kwh'), 0)} kWh")
        t["self"].setText(f"{fmt(total('self_consumed_kwh'), 0)} kWh")
        t["cost"].setText(f"{fmt(total('cost_lei'))} {CURRENCY}")
        t["income"].setText(f"{fmt(total('injected_lei'))} {CURRENCY}")
        t["saving"].setText(f"{fmt(total('self_consumed_value_lei'))} {CURRENCY}")
        last_balance = next((s.balance_lei for s in reversed(rows) if s.balance_lei is not None), None)
        t["balance"].setText(f"{fmt(last_balance)} {CURRENCY}")
        self._chart(rows)

    def _chart(self, rows) -> None:
        self.chart.removeAllSeries()
        for axis in self.chart.axes():
            self.chart.removeAxis(axis)
        produced, consumed = QBarSet("Produs"), QBarSet("Din rețea")
        produced.setColor("#F5B400")
        consumed.setColor("#4A6FA5")
        for s in rows:
            produced.append(s.produced_kwh or 0)
            consumed.append(s.consumed_kwh or 0)
        series = QBarSeries()
        series.append(produced)
        series.append(consumed)
        self.chart.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append([m[:3] for m in MONTHS_RO])
        ay = QValueAxis()
        ay.setLabelFormat("%d")
        self.chart.addAxis(ax, Qt.AlignBottom)
        self.chart.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
