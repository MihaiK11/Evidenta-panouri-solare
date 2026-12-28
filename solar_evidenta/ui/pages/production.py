"""Pagina „Producție”: luna ca un calendar, introducere rapidă și statistici.

* Calendarul: fiecare zi arată kWh, colorată după cât s-a produs.
  Selectezi o zi și scrii direct cifra (Enter salvează), Delete șterge valoarea.
* Introducere rapidă: data + kWh + Enter -> salvează și trece la ziua următoare.
* „Lipește din Excel”: o coloană de valori copiată din Excel se pune zi după zi.
"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QMessageBox, QPushButton, QSizePolicy, QSplitter,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ...config import MONTHS_RO
from ...core.calculations import month_bounds, summarize_from_repo
from ...core.darkdays import classify, dark_days
from ...core.format import days_text, fmt, signed, WEEKDAYS
from .. import theme
from ..dialogs.dark_days import DarkDaysDialog, threshold_of
from ..dialogs.paste_days import PasteDialog
from ..widgets import (Card, confirm, date_to_qdate, MonthPicker, NumField, PageHeader, parse_num,
                       qdate_to_date, scrollable)
from .production_calendar import CalendarTable, DayDelegate, ROLE_DATE, ROLE_KWH, ROLE_SRC, ROLE_WEEK

SOURCES = {"solarman": "Solarman", "manual": "introdus manual", "excel": "Excel vechi", "csv": "CSV",
           "dark": "fără lumină (0)"}


class ProductionTab(QWidget):
    sync_requested = Signal()
    period_requested = Signal()
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.max_kwh = 0.0
        self.data: dict[date, tuple[float, str]] = {}
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- ce e aici + de unde vin datele
        header = PageHeader("Producție", "Cât au produs panourile în fiecare zi")
        self.source_status = QLabel()
        self.source_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.actions.addWidget(self.source_status)
        self.period_btn = QPushButton("Adu o perioadă…")
        self.period_btn.setToolTip("Alegi luna, anul sau tot istoricul; vezi ce diferă înainte de salvare")
        self.period_btn.clicked.connect(self.period_requested.emit)
        self.sync_btn = QPushButton("⟳  Aduce din Solarman")
        self.sync_btn.setProperty("primary", True)
        self.sync_btn.setToolTip("Aduce zilele noi: de la ultima zi adusă (minus 3 zile) până azi")
        self.sync_btn.clicked.connect(self.sync_requested.emit)
        header.actions.addWidget(self.period_btn)
        header.actions.addWidget(self.sync_btn)
        root.addWidget(header)

        top = QHBoxLayout()
        prev_btn = QPushButton("◀")
        prev_btn.setToolTip("Luna anterioară (Page Up)")
        prev_btn.setShortcut("PgUp")
        prev_btn.setFixedWidth(40)
        prev_btn.clicked.connect(lambda: self.shift_month(-1))
        self.picker = MonthPicker()
        self.picker.changed.connect(lambda _: self.refresh())
        next_btn = QPushButton("▶")
        next_btn.setToolTip("Luna următoare (Page Down)")
        next_btn.setShortcut("PgDown")
        next_btn.setFixedWidth(40)
        next_btn.clicked.connect(lambda: self.shift_month(1))
        today_btn = QPushButton("Luna curentă")
        today_btn.clicked.connect(lambda: self.picker.setValue(f"{date.today():%Y-%m}"))
        for w in (prev_btn, self.picker, next_btn, today_btn):
            top.addWidget(w)
        top.addStretch()
        self.dark_list_btn = QPushButton("🌙  Zile fără lumină")
        self.dark_list_btn.setToolTip("Lista tuturor zilelor în care panourile n-au produs nimic sau aproape nimic")
        self.dark_list_btn.clicked.connect(self._show_dark_days)
        top.addWidget(self.dark_list_btn)
        root.addLayout(top)

        # --- carduri
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.c_total = Card("Total lună", "produced")
        self.c_avg = Card("Medie pe zi", "produced")
        self.c_best = Card("Cea mai bună zi", "injected")
        self.c_days = Card("Zile cu date", "accent")
        self.c_cmp = Card("Față de anul trecut", "accent")
        for card in (self.c_total, self.c_avg, self.c_best, self.c_days, self.c_cmp):
            card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)   # nu cresc pe ecran mare
            cards.addWidget(card)
        root.addLayout(cards)

        split = QSplitter(Qt.Horizontal)

        # --- calendar
        cal_box = QWidget()
        cl = QVBoxLayout(cal_box)
        cl.setContentsMargins(0, 0, 0, 0)
        self.table = CalendarTable(6, 8)
        self.table.setHorizontalHeaderLabels([d.capitalize() for d in WEEKDAYS] + ["Total săpt."])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Fixed)
        self.table.setColumnWidth(7, 90)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setMinimumSectionSize(40)
        self.table.setShowGrid(False)
        # calendarul încape mereu întreg: fără derulare automată la click (altfel „sare” puțin)
        self.table.setAutoScroll(False)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.AnyKeyPressed
                                   | QAbstractItemView.EditKeyPressed)
        self.table.setItemDelegate(DayDelegate(self))
        self.table.setMinimumHeight(260)
        self.table.setStyleSheet("QTableWidget { background: transparent; border: none; }")
        self.table.currentCellChanged.connect(lambda *_: self._on_cell_changed())
        self.table.delete_pressed.connect(self._delete_selected)
        cl.addWidget(self.table, 1)
        legend = QLabel("Selectează o zi și scrie direct cifra (Enter salvează) • dublu-click editează • "
                        "Delete șterge • ✎ = introdus manual • 🌙 = fără lumină sau foarte puțină • "
                        "roșu = zi trecută fără date")
        legend.setObjectName("Muted")
        legend.setWordWrap(True)
        cl.addWidget(legend)
        split.addWidget(cal_box)

        # --- panou dreapta
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)

        quick = QGroupBox("Introducere rapidă")
        ql = QGridLayout(quick)
        self.q_date = QDateEdit(date_to_qdate(date.today()))
        self.q_date.setCalendarPopup(True)
        self.q_date.setDisplayFormat("dddd, dd.MM.yyyy")
        self.q_date.dateChanged.connect(lambda _: self._sync_quick_value())
        self.q_value = NumField("cât s-a produs")
        self.q_value.returnPressed.connect(self._quick_save)
        save = QPushButton("Salvează și treci la ziua următoare  ⏎")
        save.setProperty("primary", True)
        save.clicked.connect(self._quick_save)
        self.q_info = QLabel("")
        self.q_info.setObjectName("Muted")
        self.q_info.setWordWrap(True)
        # rezervăm loc pentru 2 rânduri, ca panoul să nu-și schimbe înălțimea
        # (altfel calendarul „sare” la primul click)
        self.q_info.setFixedHeight(self.q_info.fontMetrics().lineSpacing() * 2 + 4)
        ql.addWidget(QLabel("Ziua:"), 0, 0)
        ql.addWidget(self.q_date, 0, 1)
        ql.addWidget(QLabel("kWh:"), 1, 0)
        ql.addWidget(self.q_value, 1, 1)
        ql.addWidget(save, 2, 0, 1, 2)
        ql.addWidget(self.q_info, 3, 0, 1, 2)
        many = QPushButton("Lipește mai multe zile din Excel…")
        many.setProperty("link", True)
        many.setToolTip("Copiezi din Excel producția pe mai multe zile și o pui aici dintr-o dată")
        many.clicked.connect(self._paste_many)
        ql.addWidget(many, 4, 0, 1, 2)
        sl.addWidget(quick)

        check = QGroupBox("Verificare")
        ckl = QVBoxLayout(check)
        self.check_label = QLabel()
        self.check_label.setTextFormat(Qt.RichText)
        self.check_label.setWordWrap(True)
        self.check_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ckl.addWidget(self.check_label)
        self.dark_btn = QPushButton()
        self.dark_btn.setProperty("link", True)
        self.dark_btn.setToolTip("Iarna, în zilele fără lumină, invertorul nu pornește și aplicația nu trimite "
                                 "nimic. Pune 0 la zilele astea ca să nu mai apară ca lipsă.\n"
                                 "Dacă Solarman aduce totuși date pentru ele, le înlocuiește.")
        self.dark_btn.clicked.connect(self._fill_dark_days)
        ckl.addWidget(self.dark_btn)
        sl.addWidget(check)

        self.day_info = QLabel("")
        self.day_info.setWordWrap(True)
        self.day_info.setFixedHeight(self.day_info.fontMetrics().lineSpacing() * 2 + 4)
        self.day_info.setObjectName("Muted")
        sl.addWidget(self.day_info)

        self.chart = QChart()
        self.chart.setBackgroundVisible(False)
        self.chart.legend().hide()
        self.chart.setMargins(QMargins(0, 0, 0, 0))
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        view.setMinimumHeight(150)
        view.setStyleSheet("background: transparent")
        view.setViewportUpdateMode(QChartView.FullViewportUpdate)
        sl.addWidget(view, 1)
        split.addWidget(scrollable(side))
        split.setSizes([760, 380])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def shift_month(self, delta: int) -> None:
        y, m = map(int, self.picker.value().split("-"))
        m += delta
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
        self.picker.setValue(f"{y:04d}-{m:02d}")

    def refresh(self) -> None:
        self.picker.set_years(self.repo.years_with_data())
        month = self.picker.value()
        first, last = month_bounds(month)
        self.data = self.repo.production_between(first, last)
        self.max_kwh = max((v for v, _ in self.data.values()), default=0.0)
        self.dark_threshold = threshold_of(self.repo)
        year_start, year_end = date(first.year, 1, 1), min(date(first.year, 12, 31), date.today())
        in_year = [d for d in dark_days(self.repo.production_between(year_start, year_end), year_start, year_end,
                                        self.dark_threshold) if d.kind != "missing"]
        self.dark_list_btn.setText(f"🌙  Zile fără lumină în {first.year}: {len(in_year)}")

        keep = self.table.currentIndex()
        self.table.blockSignals(True)
        self.table.clearContents()
        offset = first.weekday()
        rows = (offset + last.day + 6) // 7
        for r in range(6):
            self.table.setRowHidden(r, r >= rows)
        for i in range(42):
            item = QTableWidgetItem()
            day = i - offset + 1
            if 1 <= day <= last.day:
                d = date(first.year, first.month, day)
                kwh, src = self.data.get(d, (None, None))
                item.setData(ROLE_DATE, d.isoformat())
                item.setData(ROLE_KWH, kwh)
                item.setData(ROLE_SRC, src)
                item.setToolTip(f"{d:%d.%m.%Y}: " + (f"{fmt(kwh)} kWh ({SOURCES.get(src, src)})"
                                                     if kwh is not None else "fără date"))
            else:
                item.setFlags(Qt.NoItemFlags)
            self.table.setItem(i // 7, i % 7, item)
        for r in range(rows):
            week_days = [first + timedelta(days=7 * r + c - offset) for c in range(7)]
            total = sum(self.data[d][0] for d in week_days if d in self.data)
            wk = QTableWidgetItem()
            wk.setData(ROLE_WEEK, total)
            wk.setFlags(Qt.NoItemFlags)
            wk.setToolTip("Total producție în săptămâna asta")
            self.table.setItem(r, 7, wk)
        self.table.blockSignals(False)
        if keep.isValid() and self.table.item(keep.row(), keep.column()).data(ROLE_DATE):
            self.table.setCurrentCell(keep.row(), keep.column())
        self._fit_calendar()
        self._stats(first, last)
        self._chart(first, last)
        self._checks(month, first, last)
        self._status()
        if getattr(self, "_shown_month", None) != month:
            self._shown_month = month
            self.q_date.setDate(date_to_qdate(self._next_day_to_fill(first, last)))
        self._show_selected()
        self._sync_quick_value()

    def _next_day_to_fill(self, first: date, last: date) -> date:
        """Prima zi trecută fără date din lună; altfel azi (luna curentă) sau 1 ale lunii."""
        today = date.today()
        for i in range(last.day):
            d = first + timedelta(days=i)
            if d < today and d not in self.data:
                return d
        return today if first <= today <= last else first

    def _status(self) -> None:
        last_sync = self.repo.get_setting("solarman_last_sync")
        configured = bool(self.repo.get_setting("solarman_station_id"))
        if last_sync:
            text = f"Ultima sincronizare Solarman:<br><b>{date.fromisoformat(last_sync):%d.%m.%Y}</b>"
            info = self.repo.get_setting("solarman_last_sync_info")
            if info:
                text += f"<br><span style='color:{theme.c('muted')}'>{info}</span>"
        elif configured:
            text = "Solarman configurat,<br>încă nesincronizat"
        else:
            text = (f"<span style='color:{theme.c('muted')}'>Solarman neconfigurat —<br>"
                    "date de mână sau din Excel</span>")
        self.source_status.setText(text)

    def _checks(self, month: str, first: date, last: date) -> None:
        ok, warn, muted = theme.c("ok_fg"), theme.c("warn_fg"), theme.c("muted")
        lines = []
        [s] = summarize_from_repo(self.repo, [month])
        vals = s.sources.get("produced", {})
        days_sum = vals.get("Aplicație (suma zilelor)")
        for label, name in (("Invertor (Total)", "contorul invertorului"),
                            ("Aplicație (contor total)", "contorul aplicației")):
            counter = vals.get(label)
            if counter is None:
                lines.append(f"<span style='color:{muted}'>– {name[0].upper() + name[1:]} nu e notat pentru "
                             "luna asta (pagina Contor)</span>")
            elif days_sum is None:
                lines.append(f"<span style='color:{muted}'>– {name[0].upper() + name[1:]}: "
                             f"{fmt(counter)} kWh în lună</span>")
            elif abs(days_sum - counter) > max(2, counter * 0.02):
                lines.append(f"<span style='color:{warn}'>⚠ Suma zilelor {fmt(days_sum)} kWh ≠ {name} "
                             f"{fmt(counter)} kWh (diferență {fmt(abs(days_sum - counter))})</span>")
            else:
                lines.append(f"<span style='color:{ok}'>✓ Suma zilelor se potrivește cu {name}</span>")
        missing = [first + timedelta(days=i) for i in range(last.day)
                   if first + timedelta(days=i) < date.today() and first + timedelta(days=i) not in self.data]
        self._missing = missing
        self.dark_btn.setVisible(bool(missing))
        if missing:
            self.dark_btn.setText(f"🌙  N-a fost lumină? Pune 0 la cele {days_text(len(missing))} lipsă"
                                  if len(missing) > 1 else "🌙  N-a fost lumină în ziua aceea? Pune 0")
            shown = ", ".join(f"{d.day}" for d in missing[:12]) + ("…" if len(missing) > 12 else "")
            lines.append(f"<span style='color:{warn}'>⚠ Lipsesc zilele: {shown}</span>")
        elif self.data:
            lines.append(f"<span style='color:{ok}'>✓ Toate zilele trecute au date</span>")
        counts: dict[str, int] = {}
        for _v, src in self.data.values():
            counts[src] = counts.get(src, 0) + 1
        if counts:
            lines.append(f"<span style='color:{muted}'>Sursa: "
                         + " • ".join(f"{SOURCES.get(k, k)} {n} zile" for k, n in counts.items()) + "</span>")
        self.check_label.setText("<br>".join(lines))

    def _fill_dark_days(self) -> None:
        days = getattr(self, "_missing", [])
        if not days:
            return
        listed = ", ".join(f"{d:%d.%m}" for d in days[:15]) + ("…" if len(days) > 15 else "")
        if not confirm(self, "Zile fără lumină",
                       f"Pun 0 kWh (fără lumină) la {len(days)} zile: {listed}?\n\n"
                       "Dacă mai târziu Solarman aduce date pentru ele, valorile reale le înlocuiesc."):
            return
        self.repo.upsert_production_many([(d, 0.0) for d in days], source="dark")
        self.refresh()
        self.data_changed.emit()

    def _show_dark_days(self) -> None:
        dlg = DarkDaysDialog(self.repo, int(self.picker.value()[:4]), self)
        dlg.day_chosen.connect(self._go_to_day)
        dlg.threshold_changed.connect(self.refresh)
        dlg.exec()

    def _go_to_day(self, d: date) -> None:
        self.picker.setValue(f"{d:%Y-%m}")
        self.select_day(d)

    # --- calendarul se potrivește mereu în spațiul disponibil ----------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_calendar)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_calendar)

    def _fit_calendar(self) -> None:
        rows = [r for r in range(6) if not self.table.isRowHidden(r)]
        if not rows:
            return
        avail = self.table.viewport().height()
        h = max(40, avail // len(rows))
        for r in rows:
            if self.table.rowHeight(r) != h:
                self.table.setRowHeight(r, h)

    def _stats(self, first: date, last: date) -> None:
        values = {d: v for d, (v, _) in self.data.items()}
        total = sum(values.values())
        n = len(values)
        past_days = sum(1 for i in range(last.day) if first + timedelta(days=i) < date.today())
        missing = sum(1 for i in range(last.day)
                      if first + timedelta(days=i) < date.today() and first + timedelta(days=i) not in values)
        self.c_total.set(f"{fmt(total)} kWh" if n else "—")
        self.c_avg.set(f"{fmt(total / n)} kWh" if n else "—",
                       f"cea mai slabă zi: {fmt(min(values.values()))} kWh" if n else "")
        if n:
            best = max(values, key=values.get)
            self.c_best.set(f"{fmt(values[best])} kWh", f"{best:%d.%m} ({WEEKDAYS[best.weekday()]})")
        else:
            self.c_best.set("—")
        dark = sum(classify(d, v, self.dark_threshold) in ("zero", "low") for d, v in values.items())
        state = (("lipsește 1 zi" if missing == 1 else f"lipsesc {missing} zile trecute") if missing else
                 ("complet ✓" if past_days and n >= past_days else ""))
        self.c_days.set(f"{n} / {last.day}", " • ".join(x for x in (state, f"🌙 {dark} fără lumină" if dark else "") if x),
                        "warn_fg" if missing else "ok_fg")
        # comparăm aceleași zile: pentru luna în curs, doar zilele care au date acum
        compared_days = sorted(values)
        prev_total, prev_n = None, 0
        if compared_days:
            prev_vals = []
            for d in compared_days:
                try:
                    pd = d.replace(year=d.year - 1)
                except ValueError:  # 29 februarie
                    continue
                got = self.repo.production_between(pd, pd).get(pd)
                if got:
                    prev_vals.append(got[0])
            prev_n = len(prev_vals)
            prev_total = sum(prev_vals) if prev_vals else None
        if prev_total and prev_n == len(compared_days):
            diff = (total - prev_total) / prev_total * 100
            whole = len(compared_days) == last.day
            period = (f"{MONTHS_RO[first.month - 1]} {first.year - 1}" if whole else
                      f"aceleași {len(compared_days)} zile din {first.year - 1}")
            self.c_cmp.set(f"{signed(diff, 0)}%",
                           f"{period}: {fmt(prev_total, 0)} kWh",
                           "ok_fg" if diff >= 0 else "warn_fg")
        else:
            self.c_cmp.set("—", "nu sunt date pe anul trecut")

    def _chart(self, first: date, last: date) -> None:
        # seria și axele se creează o singură dată; la refresh se schimbă doar valorile
        if not hasattr(self, "_bars"):
            self._bars = QBarSet("kWh")
            self._series = QBarSeries()
            self._series.setBarWidth(0.8)
            self._series.append(self._bars)
            self.chart.addSeries(self._series)
            self._ax, self._ay = QBarCategoryAxis(), QValueAxis()
            self._ay.setLabelFormat("%d")
            self._ax.setLabelsVisible(False)
            self._ax.setGridLineVisible(False)
            self._ax.setTitleText("zilele lunii")
            self.chart.addAxis(self._ax, Qt.AlignBottom)
            self.chart.addAxis(self._ay, Qt.AlignLeft)
            self._series.attachAxis(self._ax)
            self._series.attachAxis(self._ay)
            self.chart.setTitle("Producție pe zile (kWh)")
        values = [self.data.get(first + timedelta(days=i), (0, None))[0] or 0 for i in range(last.day)]
        self._bars.remove(0, self._bars.count())
        self._bars.append(values)
        self._ax.clear()
        self._ax.append([str(i + 1) for i in range(last.day)])
        top = max(values, default=0)
        step = 5 if top <= 25 else 10
        ymax = max(step, (int(top * 1.05) // step + 1) * step)
        self._ay.setRange(0, ymax)
        self._ay.setTickCount(ymax // step + 1)
        # culori după temă
        self._bars.setColor(theme.qc("produced"))
        self._bars.setBorderColor(theme.qc("produced"))
        for axis in (self._ax, self._ay):
            axis.setLabelsColor(theme.qc("muted"))
            axis.setGridLineColor(theme.qc("border"))
            axis.setLinePenColor(theme.qc("border"))
            axis.setTitleBrush(QBrush(theme.qc("muted")))
        self.chart.setTitleBrush(QBrush(theme.qc("text")))

    # --- selecție / editare -------------------------------------------------
    def _selected_date(self) -> date | None:
        item = self.table.currentItem()
        iso = item.data(ROLE_DATE) if item else None
        return date.fromisoformat(iso) if iso else None

    def _show_selected(self) -> None:
        d = self._selected_date()
        if not d:
            self.day_info.setText("")
            return
        kwh, src = self.data.get(d, (None, None))
        self.day_info.setText(
            f"<b>{WEEKDAYS[d.weekday()].capitalize()}, {d:%d.%m.%Y}</b><br>"
            + (f"{fmt(kwh)} kWh — sursa: {SOURCES.get(src, src)}" if kwh is not None else "fără date"))

    def _on_cell_changed(self) -> None:
        self._show_selected()
        d = self._selected_date()
        if d:
            self.q_date.setDate(date_to_qdate(d))

    def select_day(self, d: date) -> None:
        first, _ = month_bounds(self.picker.value())
        if f"{d:%Y-%m}" == self.picker.value():
            i = first.weekday() + d.day - 1
            self.table.setCurrentCell(i // 7, i % 7)

    def save_day(self, d: date, text: str) -> None:
        text = text.strip()
        if not text:
            self.repo.delete_production(d)
        else:
            value = parse_num(text)
            if value is None or value < 0:
                QMessageBox.warning(self, "Producție", f"„{text}” nu este un număr valid de kWh.")
                return
            self.repo.upsert_production(d, value, source="manual")
        self.refresh()
        self.data_changed.emit()

    def _delete_selected(self) -> None:
        d = self._selected_date()
        if d and d in self.data and confirm(self, "Șterge", f"Ștergi valoarea din {d:%d.%m.%Y}?"):
            self.save_day(d, "")

    # --- introducere rapidă ----------------------------------------------------
    def _sync_quick_value(self) -> None:
        d = qdate_to_date(self.q_date.date())
        first, last = month_bounds(self.picker.value())
        current = self.data.get(d) if first <= d <= last else self.repo.production_between(d, d).get(d)
        self.q_info.setText(f"Există deja {fmt(current[0])} kWh pentru ziua asta — se va înlocui."
                            if current else "")

    def _quick_save(self) -> None:
        d = qdate_to_date(self.q_date.date())
        value = self.q_value.value()
        if value is None or value < 0:
            self.q_value.setFocus()
            return
        self.repo.upsert_production(d, value, source="manual")
        nxt = d + timedelta(days=1)
        if f"{nxt:%Y-%m}" != self.picker.value() and f"{d:%Y-%m}" == self.picker.value():
            self.picker.setValue(f"{nxt:%Y-%m}")
        elif f"{d:%Y-%m}" != self.picker.value():
            self.picker.setValue(f"{d:%Y-%m}")
        self.refresh()
        self.select_day(nxt)
        self.q_date.setDate(date_to_qdate(nxt))
        self.q_value.clear()
        self.q_value.setFocus()
        self.q_info.setText(f"✓ Salvat {fmt(value)} kWh pentru {d:%d.%m.%Y}. Acum: {nxt:%d.%m.%Y}")
        self.data_changed.emit()

    def _paste_many(self) -> None:
        start = self._selected_date() or qdate_to_date(self.q_date.date())
        if PasteDialog(self.repo, start, self).exec():
            self.refresh()
            self.data_changed.emit()
