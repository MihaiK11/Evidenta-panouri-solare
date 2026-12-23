"""Tab „Sumar”: cât ieșim în plus pe perioada aleasă (an / trimestru / lună),
tabelul pe luni, explicația în cuvinte și graficul.

Coloanele de bani urmează formula, de la stânga la dreapta:
    + Primit  + Economisit  − Plătit  = Ieșim în plus
Fiecare titlu de coloană are „ⓘ”: click pe el -> explicația completă.
Celulele colorate portocaliu = sursele (aplicație / factură / contor) diferă.
"""
from __future__ import annotations

from PySide6.QtCharts import (QBarCategoryAxis, QBarSet, QChart, QChartView, QStackedBarSeries,
                              QValueAxis)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..config import CURRENCY, MONTHS_RO
from ..core.calculations import months_of_year, summarize_from_repo
from . import theme
from .common import YearCombo, fmt, num_item, text_item

# (cheie, titlu, atribut din MonthSummary, sursa pentru diferențe, explicație scurtă, explicație completă)
COLUMNS = [
    ("produced", "Produs de\npanouri", "produced_kwh", "produced",
     "Câți kWh au produs panourile.",
     "<b>Produs de panouri (kWh)</b><br>Toată energia produsă de panouri în lună."
     "<br><br><b>De unde se ia:</b> din aplicația SOLARMAN — suma producției pe zile. "
     "Dacă nu sunt date pe zile, se folosește diferența contorului „Total” de pe ecranul invertorului, "
     "apoi a contorului total din aplicație (citite la început și sfârșit de lună, tab-ul Contor)."
     "<br><br><b>Dacă sursele diferă</b> (suma zilelor ≠ invertor sau aplicație), celula e portocalie."),
    ("self", "Folosit direct\nîn casă", "self_consumed_kwh", None,
     "Energie din panouri consumată direct în casă, ziua.",
     "<b>Folosit direct în casă (kWh)</b><br>Energia produsă de panouri și consumată imediat în casă, "
     "în timpul zilei. Nu trece prin rețea, deci <b>nu apare pe factură și nu se plătește</b>."
     "<br><br><b>Calcul:</b> Produs de panouri − Vândut în rețea."
     "<br><br>Dacă iese negativ, una dintre cifre e greșită (de obicei producția din aplicație "
     "e incompletă)."),
    ("injected", "Vândut\nîn rețea", "injected_kwh", "injected",
     "kWh dați în rețea și plătiți de FEE-Nord.",
     "<b>Vândut în rețea (kWh)</b><br>Energia pe care panourile au trimis-o în rețea "
     "(nu a fost folosită în casă). FEE-Nord o plătește."
     "<br><br><b>De unde se ia:</b> de pe factură — „Achitat FEE-Nord (kW)” plus kWh reținuți, dacă sunt. "
     "Dacă factura lipsește, din contor (registrul de injectare, 2.8.0)."
     "<br><br><b>Dacă sursele diferă</b> (factură ≠ contor), celula e portocalie."),
    ("consumed", "Cumpărat\ndin rețea", "consumed_kwh", "consumed",
     "kWh luați din rețea, pe care îi plătim.",
     "<b>Cumpărat din rețea (kWh)</b><br>Energia luată din rețea când panourile nu produc destul "
     "(noaptea, iarna, zile înnorate). Pe aceasta o plătim."
     "<br><br><b>De unde se ia:</b> de pe factură — index sfârșit − index început. "
     "Dacă factura lipsește, din contor (registrul de consum, 1.8.0)."
     "<br><br><b>Dacă sursele diferă</b> (factură ≠ contor), celula e portocalie."),
    ("income", "+ Primit pe\nvânzare", "income_lei", None,
     "Lei primiți de la FEE-Nord (+ compensații).",
     "<b>+ Primit pe vânzare (lei)</b><br>Banii plătiți de FEE-Nord pentru energia vândută în rețea "
     "(„Achitat FEE-Nord (lei)” de pe factură), plus compensațiile de la stat, dacă sunt."
     "<br><br>Dacă pe factură nu e suma, se calculează: kWh vânduți × prețul de vânzare."),
    ("saving", "+ Economisit", "self_consumed_value_lei", None,
     "Cât ați fi plătit pentru energia folosită direct.",
     "<b>+ Economisit (lei)</b><br>Banii pe care <b>nu</b> i-ați plătit pentru că energia folosită "
     "direct în casă a venit de la panouri, nu din rețea."
     "<br><br><b>Calcul:</b> Folosit direct în casă × prețul consumului (lei/kWh de pe factură)."
     "<br><br>Nu sunt bani primiți — sunt bani nechetuiți."),
    ("cost", "− Plătit la\nfactură", "cost_lei", None,
     "Lei plătiți pentru energia cumpărată.",
     "<b>− Plătit la factură (lei)</b><br>Cât costă energia cumpărată din rețea."
     "<br><br><b>Calcul:</b> Cumpărat din rețea × prețul consumului (lei/kWh)."),
    ("gain", "= Ieșim\nîn plus", "gain_lei", None,
     "Primit + Economisit − Plătit.",
     "<b>= Ieșim în plus (lei)</b><br>Rezultatul lunii: cât câștigăm datorită panourilor."
     "<br><br><b>Calcul:</b> + Primit pe vânzare + Economisit − Plătit la factură."
     "<br><br>Verde = ieșim în plus, roșu = în minus (de obicei iarna, când panourile produc puțin)."
     "<br><br>Pentru „doar bani reali”, fără economie, vezi cardul de sus: Primit − Plătit."),
]
CHECK_INFO = ("<b>Verificări</b><br>Ce găsește aplicația când compară datele:"
              "<ul><li>factura față de contor (consum, injectare)</li>"
              "<li>suma primită față de kWh × preț</li>"
              "<li>indexul de început față de factura lunii trecute</li>"
              "<li>zile fără producție în aplicație</li>"
              "<li>suma zilelor față de contorul total din aplicație</li>"
              "<li>vândut mai mult decât produs</li></ul>")
COL_GAIN = 8
COL_CHECK = 9
GROUP_ROW, FIRST_MONTH_ROW, TOTAL_ROW = 0, 1, 13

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


def _total(rows, attr):
    vals = [getattr(s, attr) for s in rows if getattr(s, attr) is not None]
    return sum(vals) if vals else None


def _signed(v: float) -> str:
    return f"{'+' if v >= 0 else '−'}{fmt(abs(v))}"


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

    def set(self, period: str, income, comp, saving, cost, partial: bool) -> None:
        self.title.setText(f"Cât ieșim în plus — {period}")
        income_only = (income or 0) - (comp or 0)
        if income is None and cost is None:
            self.value.setText("—")
            self.value.setStyleSheet("")
        else:
            gain = (income or 0) + (saving or 0) - (cost or 0)
            self.value.setText(f"{_signed(gain)} {CURRENCY}")
            self.value.setStyleSheet(f"color:{theme.c('ok_fg' if gain >= 0 else 'warn_fg')}")
        for key, v in (("income", income_only if income is not None else None), ("comp", comp),
                       ("saving", saving), ("cost", cost)):
            name, val = self.rows[key]
            visible = key != "comp" or bool(comp)
            name.setVisible(visible)
            val.setVisible(visible)
            val.setText(f"{fmt(v)} {CURRENCY}" if v is not None else "—")
        cash = (income or 0) - (cost or 0)
        note = f"Doar bani reali (primit − plătit, fără economie): <b>{_signed(cash)} {CURRENCY}</b>"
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

        # --- an + perioadă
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
        root.addLayout(top)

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
            "house": Card("Consum total casă", "consumed"),
            "balance": Card("Sold cumulat (FEE-Nord)", "accent"),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        row.addLayout(grid, 7)
        root.addLayout(row)

        # --- tabel
        split = QSplitter(Qt.Vertical)
        table_box = QWidget()
        tl = QVBoxLayout(table_box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        self.table = QTableWidget(14, len(COLUMNS) + 2)
        headers = ["Luna"] + [f"{c[1]}  ⓘ" for c in COLUMNS] + ["Verificări  ⓘ"]
        self.table.setHorizontalHeaderLabels(headers)
        for i, col in enumerate(COLUMNS, start=1):
            self.table.horizontalHeaderItem(i).setToolTip(col[4] + "\nClick pentru detalii.")
        self.table.horizontalHeaderItem(COL_CHECK).setToolTip("Ce nu se potrivește. Click pentru detalii.")
        self.table.horizontalHeader().sectionClicked.connect(self._show_column_info)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellClicked.connect(self._row_clicked)
        self.table.setSpan(GROUP_ROW, 1, 1, 4)
        self.table.setSpan(GROUP_ROW, 5, 1, 4)
        tl.addWidget(self.table, 1)
        legend = QLabel("ⓘ Click pe titlul unei coloane pentru explicație   •   "
                        "Celulă portocalie = aplicația, factura și contorul dau cifre diferite "
                        "(ține mouse-ul pe ea)   •   Click pe o lună = explicația ei, mai jos")
        legend.setObjectName("Muted")
        legend.setWordWrap(True)
        tl.addWidget(legend)
        split.addWidget(table_box)

        # --- explicație în cuvinte + grafic
        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        self.explain_box = QFrame()
        self.explain_box.setObjectName("Card")
        el = QVBoxLayout(self.explain_box)
        el.setContentsMargins(14, 10, 14, 10)
        self.explain = QLabel()
        self.explain.setTextFormat(Qt.RichText)
        self.explain.setWordWrap(True)
        self.explain.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        el.addWidget(self.explain)
        el.addStretch()
        bl.addWidget(self.explain_box, 5)

        self.chart = QChart()
        self.chart.legend().setAlignment(Qt.AlignBottom)
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(4, 4, 4, 4))
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(200)
        view.setStyleSheet("background: transparent")
        bl.addWidget(view, 6)
        split.addWidget(bottom)
        split.setSizes([460, 260])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.year.set_years(self.repo.years_with_data())
        self.rows = summarize_from_repo(self.repo, months_of_year(self.year.year()))
        self._fill_table()
        self._chart()
        self._update_period()

    def _show_column_info(self, col: int) -> None:
        if 1 <= col <= len(COLUMNS):
            text = COLUMNS[col - 1][5]
        elif col == COL_CHECK:
            text = CHECK_INFO
        else:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Ce înseamnă coloana")
        box.setTextFormat(Qt.RichText)
        box.setText(text)
        box.exec()

    def _row_clicked(self, row: int, _col: int) -> None:
        if row == GROUP_ROW:
            return
        key = "year" if row == TOTAL_ROW else f"m{row:02d}"
        current = self.period.currentData()
        self.period.setCurrentIndex(self.period.findData("year" if key == current else key))

    def _fill_table(self) -> None:
        bold = QFont(self.table.font())
        bold.setBold(True)

        # rândul cu grupele
        self.table.setItem(GROUP_ROW, 0, text_item(""))
        for col, text, color in ((1, "ENERGIE (kWh)", "produced"), (5, "BANI (lei)", "ok_fg")):
            item = text_item(text)
            item.setTextAlignment(Qt.AlignCenter)
            item.setFont(bold)
            bg = QColor(theme.c(color))
            bg.setAlphaF(0.22)
            item.setBackground(bg)
            self.table.setItem(GROUP_ROW, col, item)
        self.table.setItem(GROUP_ROW, COL_CHECK, text_item(""))

        for i, s in enumerate(self.rows):
            r = FIRST_MONTH_ROW + i
            self.table.setItem(r, 0, text_item(MONTHS_RO[i]))
            for c, col in enumerate(COLUMNS, start=1):
                v = getattr(s, col[2])
                item = num_item(v)
                if c == COL_GAIN and v is not None:
                    item.setText(_signed(v))
                    item.setForeground(theme.qc("ok_fg" if v >= 0 else "warn_fg"))
                    item.setFont(bold)
                elif v is not None and v < 0:
                    item.setForeground(theme.qc("warn_fg"))
                src_key = col[3]
                if src_key and src_key in s.mismatches:
                    item.setBackground(theme.qc("diff_bg"))
                    item.setToolTip("Sursele dau cifre diferite:\n"
                                    + s.mismatches[src_key].replace(" • ", "\n"))
                elif src_key and len(s.sources.get(src_key, {})) >= 2:
                    item.setToolTip("Sursele se potrivesc:\n" + "\n".join(
                        f"{k}: {fmt(x)} kWh" for k, x in s.sources[src_key].items()))
                self.table.setItem(r, c, item)
            if s.checks:
                check = text_item("⚠  " + "  •  ".join(s.checks))
                check.setBackground(theme.qc("warn_bg"))
                check.setForeground(theme.qc("warn_fg"))
                check.setToolTip("\n".join(f"• {x}" for x in s.checks))
            else:
                check = text_item("✓  în regulă" if s.invoice else "")
                check.setForeground(theme.qc("ok_fg"))
            self.table.setItem(r, COL_CHECK, check)

        self.table.setItem(TOTAL_ROW, 0, text_item("Total an"))
        for c, col in enumerate(COLUMNS, start=1):
            v = _total(self.rows, col[2])
            item = num_item(v)
            if c == COL_GAIN and v is not None:
                item.setText(_signed(v))
                item.setForeground(theme.qc("ok_fg" if v >= 0 else "warn_fg"))
            self.table.setItem(TOTAL_ROW, c, item)
        self.table.setItem(TOTAL_ROW, COL_CHECK, text_item(""))
        for c in range(self.table.columnCount()):
            item = self.table.item(TOTAL_ROW, c)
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

        for i in range(12):
            selected = key != "year" and (i + 1) in months
            for c in range(COL_CHECK):
                item = self.table.item(FIRST_MONTH_ROW + i, c)
                if item and item.background().color() != theme.qc("diff_bg"):
                    item.setBackground(QBrush(theme.qc("selected_row")) if selected else QBrush())

        produced, self_kwh = _total(rows, "produced_kwh"), _total(rows, "self_consumed_kwh")
        injected, consumed = _total(rows, "injected_kwh"), _total(rows, "consumed_kwh")
        cost, saving = _total(rows, "cost_lei"), _total(rows, "self_consumed_value_lei")
        income, house = _total(rows, "income_lei"), _total(rows, "house_consumption_kwh")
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

        names = {"produced": "Producție", "consumed": "Cumpărat din rețea", "injected": "Vândut în rețea"}
        diffs = [f"<b>{MONTHS_RO[s.month_no - 1]}</b> – {names[k]}: {txt}"
                 for s in rows for k, txt in s.mismatches.items()]
        if diffs:
            parts.append(f"<br><br><span style='color:{warn}'><b>Surse care nu se potrivesc</b></span><br>"
                         + "<br>".join(diffs)
                         + "<br><i>Calculele folosesc producția din aplicație (pe zile) și cifrele "
                           "de pe factură; contorul servește la verificare.</i>")
        self.explain.setText("".join(parts))

    def _chart(self) -> None:
        self.chart.removeAllSeries()
        for axis in self.chart.axes():
            self.chart.removeAxis(axis)
        text = theme.qc("text")
        self.chart.setTitle("Cât ieșim în plus pe luni (lei)")
        self.chart.setTitleBrush(QBrush(text))
        self.chart.legend().setLabelColor(text)
        plus, minus = QBarSet("În plus"), QBarSet("În minus")
        for bs, color in ((plus, "ok_fg"), (minus, "warn_fg")):
            bs.setColor(theme.qc(color))
            bs.setBorderColor(theme.qc(color))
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
