"""Pagina „Amortizare”: în cât timp se acoperă banii dați pe panouri.

* sus: suma investită, subvenția (dacă a fost) și luna în care au pornit panourile
* carduri: cât s-a recuperat, cât mai rămâne, ritmul pe lună, când se acoperă
* graficul: banii recuperați lună de lună (+ estimarea) față de investiție
* jos: câștigul pe fiecare an și explicația calculului
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCharts import QChart, QChartView, QDateTimeAxis, QLineSeries, QValueAxis
from PySide6.QtCore import QDateTime, QMargins, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from ...config import MONTHS_RO
from ...core.calculations import summarize_from_repo
from ...core.format import fmt
from ...core.payback import add_months, payback
from .. import theme
from ..widgets import Card, MonthPicker, NumField, PageHeader, scrollable


def month_text(month: str | None) -> str:
    return f"{MONTHS_RO[int(month[5:7]) - 1].lower()} {month[:4]}" if month else "—"


def duration_text(months: int) -> str:
    y, m = divmod(months, 12)
    parts = []
    if y:
        parts.append("1 an" if y == 1 else f"{y} ani")
    if m:
        parts.append("1 lună" if m == 1 else f"{m} luni")
    return " și ".join(parts) or "0 luni"


class PaybackTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        root = QVBoxLayout(self)
        root.setSpacing(10)

        root.addWidget(PageHeader("Amortizare", "În cât timp se întorc banii dați pe panouri"))

        # --- datele investiției
        box = QFrame()
        box.setObjectName("Card")
        bl = QGridLayout(box)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setHorizontalSpacing(12)
        self.amount = NumField("ex. 120000")
        self.subsidy = NumField("0 dacă n-a fost")
        self.start = MonthPicker()
        self.mode = QComboBox()
        self.mode.addItem("Venit + economisit  (cât aduc panourile)", "benefit")
        self.mode.addItem("Venit − cheltuit  (doar banii reali)", "cash")
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.mode_hint = QLabel()
        self.mode_hint.setObjectName("Muted")
        self.mode_hint.setWordWrap(True)
        save = QPushButton("Salvează")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        for r, c, label, w in [(0, 0, "Cât a costat instalația (lei):", self.amount),
                               (0, 2, "Subvenție / bani înapoi (lei):", self.subsidy),
                               (1, 0, "Panourile merg din:", self.start), (1, 2, "Cum socotim:", self.mode)]:
            bl.addWidget(QLabel(label), r, c)
            bl.addWidget(w, r, c + 1)
        bl.addWidget(save, 0, 4)
        bl.addWidget(self.mode_hint, 2, 0, 1, 5)
        bl.setColumnStretch(1, 1)
        bl.setColumnStretch(3, 1)
        root.addWidget(box)

        # --- carduri
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.c_invested = Card("Investiția", "accent")
        self.c_recovered = Card("Recuperat până acum", "injected")
        self.c_left = Card("Mai rămâne", "consumed")
        self.c_rate = Card("Ritm mediu pe lună", "produced")
        self.c_when = Card("Se acoperă în", "injected")
        for c in (self.c_invested, self.c_recovered, self.c_left, self.c_rate, self.c_when):
            cards.addWidget(c)
        root.addLayout(cards)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(True)
        self.progress.setFixedHeight(22)
        root.addWidget(self.progress)

        split = QSplitter(Qt.Horizontal)
        self.chart = QChart()
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(0, 0, 0, 0))
        self.chart.legend().setAlignment(Qt.AlignBottom)
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(180)
        view.setStyleSheet("background: transparent")
        split.addWidget(view)
        side = QFrame()
        side.setObjectName("Card")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 12, 16, 12)
        self.details = QLabel()
        self.details.setTextFormat(Qt.RichText)
        self.details.setWordWrap(True)
        self.details.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        sl.addWidget(self.details)
        sl.addStretch()
        split.addWidget(scrollable(side))
        split.setSizes([760, 420])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def _save(self) -> None:
        self.repo.set_setting("invest_amount", None if self.amount.value() is None else str(self.amount.value()))
        self.repo.set_setting("invest_subsidy", None if self.subsidy.value() is None else str(self.subsidy.value()))
        self.repo.set_setting("invest_start", self.start.value())
        self.refresh()

    def _mode_changed(self, _i: int) -> None:
        # suma scrisă, dar nesalvată încă, nu trebuie pierdută când schimbi modul
        self.repo.set_setting("invest_mode", self.mode.currentData())
        self._save()

    def refresh(self) -> None:
        mode = self.repo.get_setting("invest_mode") or "benefit"
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(max(0, self.mode.findData(mode)))
        self.mode.blockSignals(False)
        self.mode_hint.setText(
            "Primit de la FEE-Nord − plătit la factură. Nu pune la socoteală curentul economisit."
            if mode == "cash" else
            "Primit de la FEE-Nord + curentul din panouri pe care n-a mai trebuit să-l cumpărați.")
        years = self.repo.years_with_data()
        self.start.set_years(years)
        amount = self.repo.get_setting("invest_amount")
        subsidy = self.repo.get_setting("invest_subsidy")
        start = self.repo.get_setting("invest_start")
        if start is None:
            invoices = self.repo.invoices()
            start = invoices[0].month if invoices else f"{date.today():%Y-%m}"
        self.amount.setValue(float(amount) if amount else None)
        self.subsidy.setValue(float(subsidy) if subsidy else None)
        self.start.blockSignals(True)
        self.start.setValue(start)
        self.start.blockSignals(False)

        if not amount:
            for c in (self.c_invested, self.c_recovered, self.c_left, self.c_rate, self.c_when):
                c.set("—")
            self.progress.setValue(0)
            self.progress.setFormat("Scrie suma investită și apasă Salvează")
            self.details.setText("Completează sus <b>cât a costat instalația</b> și <b>luna din care merg "
                                 "panourile</b>. Câștigul pe fiecare lună se ia din facturi și producție.")
            self.chart.removeAllSeries()
            return

        invested = float(amount) - (float(subsidy) if subsidy else 0.0)
        today = date.today()
        months, m = [], start
        while m <= f"{today:%Y-%m}":
            months.append(m)
            m = add_months(m, 1)
        p = payback(summarize_from_repo(self.repo, months), invested, start, mode)

        self.c_invested.set(f"{fmt(invested, 0)} lei",
                            f"{fmt(float(amount), 0)} − subvenție {fmt(float(subsidy), 0)}" if subsidy else
                            f"din {month_text(start)}")
        self.c_recovered.set(f"{fmt(p.recovered, 0)} lei", f"{p.percent:.0f}% din investiție", "ok_fg")
        if p.remaining <= 0:
            self.c_left.set("0 lei", "investiția e acoperită 🎉", "ok_fg")
            self.c_when.set("✓ acoperită", f"din {month_text(p.done_month)}", "ok_fg")
        else:
            self.c_left.set(f"{fmt(p.remaining, 0)} lei")
            if p.months_left:
                self.c_when.set(month_text(p.payback_month).capitalize(),
                                f"mai sunt cam {duration_text(p.months_left)}")
            else:
                self.c_when.set("—", "în ritmul ăsta nu se acoperă")
        self.c_rate.set(f"{fmt(p.avg_month, 0)} lei" if p.avg_month is not None else "—",
                        f"media ultimelor {p.avg_basis} luni" if p.avg_basis else "")
        self.progress.setValue(int(p.percent * 10))
        self.progress.setFormat(f"Recuperat {fmt(p.percent, 1)}%")
        self._chart(p, invested)
        self._details(p, start, mode)

    def _details(self, p, start: str, mode: str) -> None:
        muted = theme.c("muted")
        years = "".join(f"<tr><td>{y}</td><td align=right>&nbsp;&nbsp;<b>{fmt(v, 0)} lei</b></td></tr>"
                        for y, v in sorted(p.per_year.items()))
        missing = ""
        if p.months_without_data:
            shown = ", ".join(month_text(m) for m in p.months_without_data[:6])
            more = "…" if len(p.months_without_data) > 6 else ""
            missing = (f"<p style='color:{theme.c('warn_fg')}'>⚠ {len(p.months_without_data)} luni fără date "
                       f"(fără factură și producție), socotite 0: {shown}{more}</p>")
        if mode == "cash":
            title = "Venit − cheltuit, pe ani"
            how = ("În fiecare lună: <b>bani primiți</b> pe energia vândută (+ compensații) "
                   "− <b>bani plătiți</b> pe curentul luat din rețea.<br>"
                   "Arată doar banii care intră și ies din buzunar. Curentul economisit nu intră, deci "
                   "investiția pare că se acoperă mai greu decât în realitate; iarna, luna poate ieși pe minus.")
        else:
            title = "Câștigul adus de panouri, pe ani"
            how = ("În fiecare lună, panourile aduc: <b>bani primiți</b> pe energia vândută "
                   "+ <b>bani economisiți</b> (energia folosită direct de casă, pe care altfel ați fi "
                   "cumpărat-o).<br>Plata pe curentul luat din rețea <b>nu se scade</b>: ați fi plătit-o și "
                   "fără panouri (chiar mai mult).")
        prudent = ""
        if p.remaining > 0:
            when = (f"abia prin <b>{month_text(p.prudent_month)}</b> (cam {duration_text(p.prudent_months)})"
                    if p.prudent_month else "<b>nu s-ar mai acoperi</b> în ritmul ăsta")
            prudent = (f"<p><b>Dacă prețul la vânzare scade</b><br>Din 25 decembrie 2026 legea 251/2026 leagă prețul "
                       "energiei vândute de bursa din România. Pentru contractele vechi formula de acum rămâne o "
                       f"vreme. Dacă s-ar primi cam jumătate (53%), investiția s-ar acoperi {when}.</p>".replace(
                           "s-ar acoperi <b>nu s-ar mai acoperi</b>", "<b>nu s-ar mai acoperi</b>"))
        self.details.setText(
            f"<b>{title}</b>"
            f"<table cellspacing=2 style='margin-top:4px'>{years}</table>"
            f"{missing}"
            f"<p><b>Cum se calculează</b><br>"
            f"{how}</p>"
            f"<p><b>Estimarea</b> folosește media ultimelor {p.avg_basis} luni cu date — un an întreg prinde "
            f"și vara, și iarna — și ține cont că panourile pierd cam 0,5% pe an.</p>"
            f"{prudent}"
            f"<p style='color:{muted}'>Socotit din {month_text(start)} până în {month_text(p.last_month)} "
            f"({p.months_with_data} luni cu date).</p>")
        self.details.setMinimumHeight(self.details.heightForWidth(max(self.details.width(), 380)) + 8)

    def _chart(self, p, invested: float) -> None:
        self.chart.removeAllSeries()
        for axis in self.chart.axes():
            self.chart.removeAxis(axis)
        if not p.cumulative:
            return

        def ms(month: str) -> float:
            return QDateTime(int(month[:4]), int(month[5:7]), 1, 0, 0, 0).toMSecsSinceEpoch()

        got = QLineSeries()
        got.setName("Recuperat")
        for m, v in p.cumulative:
            got.append(ms(m), v)
        got.setPen(QPen(theme.qc("injected"), 3))
        series = [got]
        end = p.cumulative[-1][0]
        if p.remaining > 0 and p.months_left and p.avg_month:
            proj = QLineSeries()
            proj.setName("Estimare")
            last_v = p.cumulative[-1][1]
            proj.append(ms(end), last_v)
            for m, v in p.projection:
                proj.append(ms(m), v)
            pen = QPen(theme.qc("injected"), 2, Qt.DashLine)
            proj.setPen(pen)
            series.append(proj)
            end = p.payback_month
        goal = QLineSeries()
        goal.setName("Investiția")
        goal.append(ms(p.cumulative[0][0]), invested)
        goal.append(ms(end), invested)
        goal.setPen(QPen(theme.qc("consumed"), 2))
        series.append(goal)

        ax = QDateTimeAxis()
        ax.setFormat("MM.yyyy")
        ax.setTickCount(8)
        ay = QValueAxis()
        top = max(invested, max(v for _m, v in p.cumulative)) * 1.08
        ay.setRange(min(0, min(v for _m, v in p.cumulative)), top)
        ay.setLabelFormat("%.0f")
        ay.setTickCount(6)
        ay.applyNiceNumbers()
        self.chart.addAxis(ax, Qt.AlignBottom)
        self.chart.addAxis(ay, Qt.AlignLeft)
        for s in series:
            self.chart.addSeries(s)
            s.attachAxis(ax)
            s.attachAxis(ay)
        ax.setRange(QDateTime.fromMSecsSinceEpoch(int(ms(p.cumulative[0][0]))),
                    QDateTime.fromMSecsSinceEpoch(int(ms(end))))
        text = theme.qc("text")
        for axis in (ax, ay):
            axis.setLabelsColor(text)
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
        self.chart.legend().setLabelColor(text)
        self.chart.setTitle("Bani recuperați, adunați lună de lună (lei)")
        self.chart.setTitleBrush(text)
