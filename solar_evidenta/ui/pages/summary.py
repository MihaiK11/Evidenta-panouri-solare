"""Pagina „Sumar”: cât ieșim în plus pe perioada aleasă (an / trimestru / lună).

Sus: anul și un rând de butoane pentru lună sau trimestru, rezultatul și cardurile.
Jos: „După act / după contor” (tabele), „Grafice act / contor” și, la sfârșit, „Grafic și explicații”
(pe scurt în cuvinte, ce e de verificat, ce înseamnă fiecare cifră).
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCharts import QBarCategoryAxis, QBarSet, QChart, QChartView, QStackedBarSeries, QValueAxis
from PySide6.QtCore import QMargins, Qt, Signal
from PySide6.QtGui import QBrush, QFont, QPainter
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout,
                               QWidget)

from ...config import CURRENCY
from ...core.calculations import months_of_year, summarize_from_repo
from ...core.format import fmt, month_label, signed
from ...core.periods import group, month_range
from ...core.todo import Todo, todo_from_repo
from .. import theme
from ..dialogs.month_info import info_html
from ..widgets import Card, PageHeader, scrollable, YearCombo
from .compare_charts import CompareCharts
from .period_strip import period_month_numbers, period_name, PeriodStrip
from .summary_compare import CompareView

GLOSSARY = [
    ("Produs de panouri", "suma zilelor din aplicația Solarman; dacă lipsesc, diferența de pe ecranul invertorului."),
    ("Dat în rețea", "cât a trecut spre rețea după contor (2.8.0). Dacă nu a fost citit pe 1, luna se estimează din "
                     "citirile din jur; fără citiri se ia de pe act."),
    ("Folosit direct în casă", "produs − dat în rețea. Nu apare pe factură și nu se plătește."),
    ("Cumpărat din rețea", "index sfârșit − index început, de pe factură."),
    ("Primit", "banii de la FEE-Nord pentru energia vândută, plus compensațiile."),
    ("Economisit", "folosit direct × prețul de cumpărare. Nu sunt bani primiți, ci bani necheltuiți."),
    ("Ieșim în plus", "primit + economisit − plătit la factură."),
    ("*", "cifră corectată: s-a vândut mai mult decât s-a produs în luna aceea, iar diferența s-a scăzut din "
          "luna vecină. Dacă lipsesc zile de producție, nu se știe cât s-a folosit."),
]


def _total(rows, attr):
    vals = [getattr(s, attr) for s in rows if getattr(s, attr) is not None]
    return sum(vals) if vals else None


class GainPanel(QFrame):
    """Rezultatul principal: Primit + Economisit − Plătit = Ieșim în plus."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        self.title = QLabel("Cât ieșim în plus")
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
            ("income", "+ Primit de la FEE-Nord pe energia vândută"),
            ("comp", "+ Compensații de la stat"),
            ("saving", "+ Economisit: energie din panouri folosită direct"),
            ("cost", "− Plătit la factură pe energia cumpărată"),
        ]):
            name, val = QLabel(text), QLabel("—")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.lines.addWidget(name, i, 0)
            self.lines.addWidget(val, i, 1)
            self.rows[key] = (name, val)
        lay.addLayout(self.lines)
        self.cash = QLabel()
        self.cash.setObjectName("Muted")
        self.cash.setWordWrap(True)
        lay.addWidget(self.cash)
        lay.addStretch()

    def set(self, period: str, income, comp, saving, cost, partial: bool, unpaid: tuple[float, float]) -> None:
        self.title.setText(f"Cât ieșim în plus — {period}")
        income_only = (income or 0) - (comp or 0)
        if income is None and cost is None:
            self.value.setText("—")
            self.value.setStyleSheet("")
        else:
            gain = (income or 0) + (saving or 0) - (cost or 0)
            self.value.setText(f"{signed(gain)} {CURRENCY}")
            self.value.setStyleSheet(f"color:{theme.c('ok_fg' if gain >= 0 else 'warn_fg')}")
        for key, v in (("income", income_only if income is not None else None), ("comp", comp),
                       ("saving", saving), ("cost", cost)):
            name, val = self.rows[key]
            visible = key != "comp" or bool(comp)
            name.setVisible(visible)
            val.setVisible(visible)
            val.setText(f"{fmt(v)} {CURRENCY}" if v is not None else "—")
        cash = (income or 0) - (cost or 0)
        note = f"Doar bani reali (primit − plătit, fără economie): <b>{signed(cash)} {CURRENCY}</b>"
        kwh, lei = unpaid
        if kwh >= 20:
            note += (f"<br><span style='color:{theme.c('warn_fg')}'>Dat în rețea, dar neplătit: "
                     f"<b>{fmt(kwh, 0)} kWh ≈ {fmt(lei, 0)} {CURRENCY}</b></span>")
        if partial:
            note += "<br>⚠ Unele luni din perioadă nu au factura introdusă."
        if income is not None or saving is not None:
            note = (f"Câștigul adus de panouri (primit + economisit): "
                    f"<b>{signed((income or 0) + (saving or 0))} {CURRENCY}</b><br>") + note
        self.cash.setText(note)
        self.cash.setToolTip("Câștigul adus de panouri = cu cât stați mai bine decât dacă nu le aveați.\n"
                             "Fără panouri ați fi plătit și energia economisită, și factura de acum.\n"
                             "„Cât ieșim în plus” scade și factura, pe care ați fi avut-o oricum.\n"
                             "Dat în rețea, dar neplătit = contorul (2.8.0) arată mai mult decât actele din aplicație. "
                             "Nu e\nadunat nicăieri; lunile se văd la „După act / după contor”.")


class SummaryTab(QWidget):
    navigate = Signal(object)      # Todo -> pagina unde se rezolvă
    open_meter = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.rows = []
        root = QVBoxLayout(self)
        root.setSpacing(10)

        header = PageHeader("Sumar", "Ce primiți, ce economisiți și ce plătiți")
        root.addWidget(header)

        # --- ce e de făcut acum
        self.todo_box = QFrame()
        self.todo_box.setObjectName("Card")
        self.todo_row = QHBoxLayout(self.todo_box)
        self.todo_row.setContentsMargins(14, 6, 14, 6)
        self.todo_row.setSpacing(18)
        root.addWidget(self.todo_box)

        # --- an + perioadă, în antet
        top = header.actions
        top.addWidget(QLabel("An:"))
        self.year = YearCombo(all_label="Toți anii")
        self.year.year_changed.connect(lambda _: self.refresh())
        top.addWidget(self.year)
        # --- luna sau trimestrul: un click alege, încă un click pe același buton revine la tot anul
        self.period = PeriodStrip()
        self.period.changed.connect(self._update_period)
        root.addWidget(self.period)

        # --- rezultat + carduri
        row = QHBoxLayout()
        row.setSpacing(10)
        self.gain = GainPanel()
        row.addWidget(self.gain, 5)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {
            "produced": Card("Produs de panouri", "produced"),
            "self": Card("Folosit direct în casă", "produced"),
            "injected": Card("Vândut în rețea", "injected"),
            "consumed": Card("Cumpărat din rețea", "consumed"),
            "house": Card("Consum total casă", "accent"),
            "balance": Card("Sold cumulat (FEE-Nord)", "accent"),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        row.addLayout(grid, 7)
        root.addLayout(row)

        self.lower = QTabWidget()
        self.compare = CompareView()
        self.compare.open_meter.connect(self.open_meter)
        self.lower.addTab(self.compare, "După act / după contor")
        self.compare_charts = CompareCharts()
        self.lower.addTab(self.compare_charts, "Grafice act / contor")

        # --- explicație în cuvinte + grafic
        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(0, 8, 0, 0)
        self.explain_box = QFrame()
        self.explain_box.setObjectName("Card")
        el = QVBoxLayout(self.explain_box)
        el.setContentsMargins(14, 10, 14, 10)
        self.explain = QLabel()
        self.explain.setTextFormat(Qt.RichText)
        self.explain.setWordWrap(True)
        self.explain.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        el.addWidget(self.explain)
        self.invoice_btn = QPushButton("🧾  Deschide factura lunii")
        self.invoice_btn.clicked.connect(lambda: self.navigate.emit(Todo("invoices", "", self._month)))
        el.addWidget(self.invoice_btn, 0, Qt.AlignLeft)
        self._month: str | None = None        # luna aleasă, dacă e una singură
        el.addStretch()
        bl.addWidget(scrollable(self.explain_box), 5)

        self.chart = QChart()
        self.chart.legend().setAlignment(Qt.AlignBottom)
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(4, 4, 4, 4))
        self.ax, self.ay = QBarCategoryAxis(), QValueAxis()      # o singură dată; se schimbă doar valorile
        self.ay.setLabelFormat("%d")
        self.chart.addAxis(self.ax, Qt.AlignBottom)
        self.chart.addAxis(self.ay, Qt.AlignLeft)
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(160)
        view.setStyleSheet("background: transparent")
        bl.addWidget(view, 6)
        self.lower.addTab(bottom, "Grafic și explicații")
        root.addWidget(self.lower, 1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.year.set_years(self.repo.years_with_data())
        year, now = self.year.year(), f"{date.today():%Y-%m}"
        self.all_years = year == 0
        months = month_range(self.repo.first_month() or now, now) if self.all_years else months_of_year(year)
        self.rows = summarize_from_repo(self.repo, months)
        self.groups = group(self.rows, "year" if self.all_years else "month")      # barele din grafic
        self.period.setVisible(not self.all_years)
        if not self.all_years:
            self.period.set_available({s.month_no for s in self.rows if s.invoice or s.produced_kwh or s.meter_deltas})
        self._chart()
        self._update_period()
        self._fill_todo()

    def _fill_todo(self) -> None:
        while self.todo_row.count():
            w = self.todo_row.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        items = todo_from_repo(self.repo)
        empty = not self.repo.years_with_data()
        self.todo_box.setVisible(not empty)
        title = QLabel("<b>De făcut:</b>" if items else
                       f"<span style='color:{theme.c('ok_fg')}'>✓ <b>Totul e la zi</b></span>: facturile, "
                       "citirea contorului și producția.")
        self.todo_row.addWidget(title)
        for item in items[:4]:
            b = QPushButton(item.text)
            b.setProperty("link", True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Deschide pagina unde se completează")
            b.clicked.connect(lambda _=False, x=item: self.navigate.emit(x))
            self.todo_row.addWidget(b)
        self.todo_row.addStretch()

    def _update_period(self) -> None:
        if not self.rows:
            return
        key = "year" if self.all_years else self.period.key
        if self.all_years:
            rows = self.rows
            period = (f"toată perioada, {month_label(rows[0].month).lower()} – "
                      f"{month_label(rows[-1].month).lower()}")
        else:
            rows = [self.rows[m - 1] for m in period_month_numbers(key)]
            period = f"{period_name(key)} {self.year.year()}"
        self._month = rows[0].month if len(rows) == 1 else None

        produced, self_kwh = _total(rows, "produced_kwh"), _total(rows, "self_consumed_kwh")
        injected, consumed = _total(rows, "injected_kwh"), _total(rows, "consumed_kwh")
        cost, saving = _total(rows, "cost_lei"), _total(rows, "self_consumed_value_lei")
        income, house = _total(rows, "income_lei"), _total(rows, "house_consumption_kwh")
        comp = sum((s.invoice.compensation_lei or 0) for s in rows if s.invoice) or 0
        days = sum(s.production_days for s in rows)
        balance = next((s.balance_lei for s in reversed(rows) if s.balance_lei is not None), None)
        partial = any(s.invoice is None and (s.produced_kwh or s.meter_deltas) for s in rows) \
            and any(s.invoice for s in rows)
        self.compare.set_rows(rows)
        self.compare_charts.set_result(self.compare.result)
        self.gain.set(period, income, comp, saving, cost, partial,
                      (self.compare.result.unpaid_kwh, self.compare.result.unpaid_lei))

        def pct(part, whole):
            return f"{part / whole * 100:.0f}% din producție" if part is not None and whole else ""

        k = self.cards
        k["produced"].set(f"{fmt(produced, 0)} kWh",
                          f"medie {fmt(produced / days, 1)} kWh/zi" if produced and days else "")
        # rate standard (autoconsum, autosuficiență), doar din lunile în care se știe cât s-a folosit
        known = [s for s in rows if s.self_consumed_kwh is not None]
        made = _total(known, "produced_kwh")
        k["self"].set(f"{fmt(self_kwh, 0)} kWh", pct(self_kwh, made))
        k["self"].setToolTip("Rata de autoconsum = folosit direct / produs")
        k["injected"].set(f"{fmt(injected, 0)} kWh", pct(_total(known, "exported_kwh"), made))
        k["house"].setToolTip("Rata de autosuficiență = folosit direct / consum total casă")
        k["consumed"].set(f"{fmt(consumed, 0)} kWh")
        k["house"].set(f"{fmt(house, 0)} kWh",
                       f"{self_kwh / house * 100:.0f}% acoperit de panouri" if house and self_kwh else "")
        k["balance"].set(f"{fmt(balance)} {CURRENCY}", "la sfârșitul perioadei")
        self._explain(period, rows, produced, self_kwh, injected, consumed, income, comp, saving, cost)

    def _explain(self, period, rows, produced, self_kwh, injected, consumed,
                 income, comp, saving, cost) -> None:
        ok, warn = theme.c("ok_fg"), theme.c("warn_fg")
        parts = [f"<b>{period[0].upper() + period[1:]}, pe scurt</b><br>"]
        if produced is not None:
            parts.append(f"Panourile au produs <b>{fmt(produced, 0)} kWh</b>. ")
        if self_kwh is not None and saving is not None:
            parts.append(f"Ați folosit direct în casă {fmt(self_kwh, 0)} kWh — adică "
                         f"<span style='color:{ok}'>{fmt(saving)} lei</span> pe care nu i-ați mai plătit. ")
        if injected is not None and income is not None:
            extra = f" (din care {fmt(comp)} lei compensații)" if comp else ""
            parts.append(f"Ați vândut {fmt(injected, 0)} kWh în rețea și ați primit "
                         f"<span style='color:{ok}'>{fmt(income)} lei</span>{extra}. ")
        if consumed is not None and cost is not None:
            parts.append(f"Ați cumpărat {fmt(consumed, 0)} kWh din rețea și ați plătit "
                         f"<span style='color:{warn}'>{fmt(cost)} lei</span>. ")
        if income is not None or cost is not None:
            gain = (income or 0) + (saving or 0) - (cost or 0)
            word = "în plus" if gain >= 0 else "în minus"
            parts.append(f"<br><b style='color:{ok if gain >= 0 else warn}'>"
                         f"Rezultat: ieșiți {word} cu {fmt(abs(gain))} lei.</b>")
        else:
            parts.append("Nu sunt încă date de factură pentru perioada asta.")

        checks = [(s, s.checks + ([f"* {s.self_note}"] if s.self_note and s.self_note not in s.checks else []))
                  for s in rows]
        checks = [(s, found) for s, found in checks if found]
        self.lower.setTabText(2, f"Grafic și explicații  ⚠ {len(checks)}" if checks else "Grafic și explicații")
        self.lower.setTabToolTip(2, "Câte luni au ceva de verificat" if checks else "")
        self.invoice_btn.setVisible(self._month is not None)
        if self._month:
            parts.append("<br><br>" + info_html(rows[0]))
        elif checks:
            parts.append(f"<p style='color:{warn}'><b>De verificat</b></p>" + "".join(
                f"<p style='margin-top:0'><b>{month_label(s.month)}</b><br>" + "<br>".join(f"• {x}" for x in found) + "</p>"
                for s, found in checks))
        parts.append("<p><b>Ce înseamnă cifrele</b></p>" + "".join(
            f"<p style='margin-top:0; margin-bottom:4px'><b>{name}</b> – {text}</p>" for name, text in GLOSSARY))
        self.explain.setText("".join(parts))

    def _chart(self) -> None:
        self.chart.removeAllSeries()
        text = theme.qc("text")
        self.chart.setTitle(f"Cât ieșim în plus pe {'ani' if self.all_years else 'luni'} (lei)")
        self.chart.setTitleBrush(QBrush(text))
        self.chart.legend().setLabelColor(text)
        plus, minus = QBarSet("În plus"), QBarSet("În minus")
        for bs, color in ((plus, "ok_fg"), (minus, "warn_fg")):
            bs.setColor(theme.qc(color))
            bs.setBorderColor(theme.qc(color))
        values = [g.total("gain_lei") or 0 for g in self.groups]
        for v in values:
            plus.append(max(v, 0))
            minus.append(min(v, 0))
        series = QStackedBarSeries()
        series.append(plus)
        series.append(minus)
        self.chart.addSeries(series)
        ax, ay = self.ax, self.ay
        ax.clear()
        ax.append([g.label if self.all_years else g.short[:3] for g in self.groups])
        lo, hi = min(values + [0]), max(values + [0])
        pad = (hi - lo) * 0.1 or 100
        ay.setRange(lo - (pad if lo < 0 else 0), hi + pad)
        ay.applyNiceNumbers()
        for axis in (ax, ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
        series.attachAxis(ax)
        series.attachAxis(ay)
