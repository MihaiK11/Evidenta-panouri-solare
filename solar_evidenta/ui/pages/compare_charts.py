"""Sumar → „Grafice act / contor”: aceeași mărime în trei grafice: după act, după contor și aplicație, diferența."""
from __future__ import annotations

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QBrush, QCursor, QFont, QPainter
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from ...config import MONTHS_RO
from ...core.compare import Comparison
from ...core.format import fmt, month_label, signed
from .. import theme

MEASURES = [("Ieșim în plus", "gain", "lei"), ("Primit pe vânzare", "income", "lei"),
            ("Economisit", "saving", "lei"), ("Câștig din panouri", "benefit", "lei"),
            ("Dat în rețea", "exported", "kWh"), ("Folosit direct de casă", "direct", "kWh"),
            ("Consum total casă", "house", "kWh")]
CHARTS = [("După act", "accent"), ("După contor și aplicație", "ok_fg"),
          ("Diferența (contor − act)", "produced")]


class MonthBars(QChartView):
    """Un grafic cu bare pe luni. Axele se fac o singură dată: cele scoase ar rămâne desenate."""

    def __init__(self, color: str):
        super().__init__(QChart())
        self.color = color
        c = self.chart()
        c.setBackgroundVisible(False)
        c.setMargins(QMargins(2, 2, 2, 2))
        c.legend().hide()
        self.ax, self.ay = QBarCategoryAxis(), QValueAxis()
        self.ax.setTruncateLabels(False)
        self.ax.setLabelsAngle(-90)
        self.ay.setLabelFormat("%d")
        c.addAxis(self.ax, Qt.AlignBottom)
        c.addAxis(self.ay, Qt.AlignLeft)
        self.setRenderHint(QPainter.Antialiasing)
        self.setMinimumSize(200, 120)
        self.setStyleSheet("background: transparent")

    def draw(self, title: str, months: list[str], values: list[float], unit: str, span: tuple[float, float]) -> None:
        c = self.chart()
        c.removeAllSeries()
        self.values = values
        bars = QBarSet(title)
        bars.append(values)
        bars.setColor(theme.qc(self.color))
        bars.setBorderColor(theme.qc(self.color))

        def hover(on: bool, i: int) -> None:
            if on and 0 <= i < len(months):
                QToolTip.showText(QCursor.pos(), f"{month_label(months[i])}: {fmt(values[i])} {unit}", self)
            else:
                QToolTip.hideText()
        bars.hovered.connect(hover)
        series = QBarSeries()
        series.append(bars)
        series.setBarWidth(0.7)
        c.addSeries(series)
        self.ax.clear()
        self.ax.append([f"{MONTHS_RO[int(m[5:]) - 1][:3]} {m[2:4]}" for m in months])
        font = QFont(self.font())
        font.setPointSize(9 if len(months) <= 14 else 7 if len(months) <= 26 else 5)
        self.ax.setLabelsFont(font)
        lo, hi = span
        pad = (hi - lo) * 0.06 or 1
        self.ay.setRange(lo - (pad if lo < 0 else 0), hi + (pad if hi > 0 else 0))
        self.ay.setTickCount(5)
        self.ay.applyNiceNumbers()
        text = theme.qc("text")
        for axis in (self.ax, self.ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
            series.attachAxis(axis)
        c.setTitle(title)
        c.setTitleBrush(QBrush(text))


class CompareCharts(QWidget):
    def __init__(self):
        super().__init__()
        self.result = Comparison()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(QLabel("Arată:"))
        self.measure = QComboBox()
        for name, attr, unit in MEASURES:
            self.measure.addItem(f"{name} ({unit})", (attr, unit))
        self.measure.currentIndexChanged.connect(lambda _: self._draw())
        top.addWidget(self.measure)
        top.addSpacing(12)
        self.note = QLabel()
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        top.addWidget(self.note, 1)
        lay.addLayout(top)
        self.box = QWidget()
        row = QHBoxLayout(self.box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.charts = [MonthBars(color) for _name, color in CHARTS]
        for chart in self.charts:
            row.addWidget(chart, 1)
        lay.addWidget(self.box, 1)

    def set_result(self, result: Comparison) -> None:
        self.result = result
        self._draw()

    def _draw(self) -> None:
        c = self.result
        self.box.setVisible(bool(c.months))
        self.measure.setEnabled(bool(c.months))
        self.layout().setAlignment(Qt.Alignment() if c.months else Qt.AlignTop)
        if not c.months:
            self.note.setText("Nu e ce compara încă: pentru perioada asta lipsesc citirile de contor (2.8.0) sau actul.")
            return
        self.note.setText("Doar lunile care au și act, și contor. Primele două grafice au aceeași scară. "
                          "Ține mouse-ul pe o bară ca să vezi cifra.")
        attr, unit = self.measure.currentData()
        months = [m.month for m in c.months]
        act = [getattr(m.act, attr) for m in c.months]
        meter = [getattr(m.meter, attr) for m in c.months]
        diff = [b - a for a, b in zip(act, meter)]
        both = (min(0.0, *act, *meter), max(0.0, *act, *meter))
        for chart, (name, _color), values, span in zip(self.charts, CHARTS, (act, meter, diff),
                                                       (both, both, (min(0.0, *diff), max(0.0, *diff)))):
            total = sum(values)
            shown = signed(total, 0) if attr == "gain" or values is diff else fmt(total, 0)
            chart.draw(f"{name}\ntotal {shown} {unit}".replace("\n", "<br>"), months, values, unit, span)
