"""Tab „Producție”: luna ca un calendar, introducere rapidă și statistici.

* Calendarul: fiecare zi arată kWh, colorată după cât s-a produs.
  Selectezi o zi și scrii direct cifra (Enter salvează), Delete șterge valoarea.
* Introducere rapidă: data + kWh + Enter -> salvează și trece la ziua următoare.
* „Lipește din Excel”: o coloană de valori copiată din Excel se pune zi după zi.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QDialog, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSizePolicy, QSplitter, QStyle, QStyledItemDelegate, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..config import MONTHS_RO
from ..core.calculations import month_bounds, summarize_from_repo
from ..core.darkdays import classify, dark_days
from . import theme
from .common import (MonthPicker, NumField, confirm, date_to_qdate, fmt, num_item, parse_num,
                     qdate_to_date, text_item)
from .dark_dialog import DarkDaysDialog, threshold_of
from .summary_tab import Card

SOURCES = {"solarman": "Solarman", "manual": "introdus manual", "excel": "Excel vechi", "csv": "CSV",
           "dark": "fără lumină (0)"}
WEEKDAYS = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"]
ROLE_DATE = Qt.UserRole
ROLE_KWH = Qt.UserRole + 1
ROLE_SRC = Qt.UserRole + 2
ROLE_WEEK = Qt.UserRole + 3


class DayDelegate(QStyledItemDelegate):
    """Desenează o zi: numărul zilei sus-stânga, kWh mare la mijloc, fundal după valoare."""

    def __init__(self, tab: "ProductionTab"):
        super().__init__(tab)
        self.tab = tab

    def paint(self, painter: QPainter, option, index) -> None:
        iso = index.data(ROLE_DATE)
        painter.save()
        rect = option.rect.adjusted(2, 2, -2, -2)
        week = index.data(ROLE_WEEK)
        if week is not None:  # coloana „Total săpt.”
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.qc("header"))
            painter.drawRoundedRect(rect, 6, 6)
            f = QFont(option.font)
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(theme.qc("text") if week else theme.qc("muted"))
            painter.drawText(rect, Qt.AlignCenter, f"{week:.1f}".replace(".", ",") if week else "—")
            painter.restore()
            return
        if not iso:  # celulă din afara lunii
            painter.fillRect(option.rect, theme.qc("window"))
            painter.restore()
            return
        d = date.fromisoformat(iso)
        kwh = index.data(ROLE_KWH)
        src = index.data(ROLE_SRC)

        # fundal
        bg = theme.qc("base")
        night = {"zero": "fără lumină", "low": "puțină lumină"}.get(classify(d, kwh, self.tab.dark_threshold))
        if night:
            bg = theme.qc("night_bg")
        elif kwh is not None and self.tab.max_kwh > 0:
            base = theme.qc("produced")
            strength = 0.12 + 0.55 * min(kwh / self.tab.max_kwh, 1.0)
            bg = QColor(base)
            bg.setAlphaF(strength)
        elif kwh is None and d < date.today():
            bg = theme.qc("warn_bg")
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.qc("base"))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 6, 6)

        # contur: selecție / azi
        if option.state & QStyle.State_Selected:
            painter.setPen(QPen(theme.qc("accent"), 2.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 6, 6)
        elif d == date.today():
            painter.setPen(QPen(theme.qc("accent"), 1.5, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 6, 6)

        # numărul zilei
        small = QFont(option.font)
        small.setPointSizeF(option.font.pointSizeF() * 0.85)
        painter.setFont(small)
        painter.setPen(theme.qc("muted"))
        painter.drawText(rect.adjusted(7, 4, -6, 0), Qt.AlignLeft | Qt.AlignTop, str(d.day))
        marks = " ".join(m for m, on in (("✎", src == "manual"), ("🌙", night)) if on)
        if marks:
            painter.drawText(rect.adjusted(6, 4, -7, 0), Qt.AlignRight | Qt.AlignTop, marks)

        # valoarea
        big = QFont(option.font)
        big.setPointSizeF(option.font.pointSizeF() * 1.25)
        big.setBold(True)
        painter.setFont(big)
        if night:
            painter.setPen(theme.qc("text"))
            value = "0" if kwh <= 0 else f"{kwh:.2f}".replace(".", ",")
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, value)
            if rect.height() >= 70:          # pe ferestre mici rămâne doar luna din colț
                painter.setFont(small)
                painter.setPen(theme.qc("muted"))
                painter.drawText(rect.adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, night)
        elif kwh is not None:
            painter.setPen(theme.qc("text"))
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, f"{kwh:.2f}".replace(".", ","))
        elif d < date.today():
            painter.setPen(theme.qc("warn_fg"))
            painter.setFont(small)
            painter.drawText(rect.adjusted(0, 8, 0, 0), Qt.AlignCenter, "lipsă")
        painter.restore()

    def createEditor(self, parent, option, index):
        if not index.data(ROLE_DATE):
            return None
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignCenter)
        editor.setPlaceholderText("kWh")
        return editor

    def setEditorData(self, editor, index) -> None:
        kwh = index.data(ROLE_KWH)
        # când se începe editarea tastând o cifră, Qt pune singur tasta în editor
        if not editor.text():
            editor.setText(f"{kwh:g}".replace(".", ",") if kwh is not None else "")
            editor.selectAll()

    def setModelData(self, editor, model, index) -> None:
        self.tab.save_day(date.fromisoformat(index.data(ROLE_DATE)), editor.text())

    def updateEditorGeometry(self, editor, option, index) -> None:
        editor.setGeometry(option.rect.adjusted(6, 22, -6, -6))


class CalendarTable(QTableWidget):
    """Tabel 6×7 cu tastele: Delete șterge, Enter editează, săgețile navighează."""
    delete_pressed = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.state() != QAbstractItemView.EditingState:
            self.delete_pressed.emit()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.state() != QAbstractItemView.EditingState:
            self.edit(self.currentIndex())
            return
        super().keyPressEvent(event)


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
        intro = QFrame()
        intro.setObjectName("Card")
        il = QHBoxLayout(intro)
        il.setContentsMargins(16, 10, 16, 10)
        txt = QLabel("<b>Ce e aici:</b> cât au produs panourile în fiecare zi. Datele vin automat din "
                     "<b>SOLARMAN</b> (butonul din dreapta) sau le scrii de mână, din aplicația de pe telefon. "
                     "Din ele se calculează cât ați folosit direct în casă și cât ați economisit.")
        txt.setWordWrap(True)
        il.addWidget(txt, 1)
        self.source_status = QLabel()
        self.source_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        il.addWidget(self.source_status)
        self.sync_btn = QPushButton("⟳  Aduce din Solarman")
        self.sync_btn.setProperty("primary", True)
        self.sync_btn.clicked.connect(self.sync_requested.emit)
        self.sync_btn.setToolTip("Aduce zilele noi: de la ultima zi adusă (minus 3 zile) până azi")
        self.period_btn = QPushButton("📅  Adu o perioadă…")
        self.period_btn.setToolTip("Alegi luna, anul sau tot istoricul; vezi ce diferă înainte de salvare")
        self.period_btn.clicked.connect(self.period_requested.emit)
        sync_col = QVBoxLayout()
        sync_col.setSpacing(4)
        sync_col.addWidget(self.sync_btn)
        sync_col.addWidget(self.period_btn)
        il.addLayout(sync_col)
        root.addWidget(intro)

        # --- navigare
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
        self.table.setHorizontalHeaderLabels(WEEKDAYS + ["Total săpt."])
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
        self.table.setMinimumHeight(330)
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
        self.q_value = NumField("kWh produși în ziua respectivă")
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
        many = QPushButton("📋  Am valorile într-un Excel — adaug mai multe zile deodată…")
        many.setFlat(True)
        many.setStyleSheet(f"text-align:left; border:none; padding:4px 0; color:{theme.c('accent')}")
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
        self.check_label.setFixedHeight(self.check_label.fontMetrics().lineSpacing() * 5 + 6)
        ckl.addWidget(self.check_label)
        self.dark_btn = QPushButton()
        self.dark_btn.setFlat(True)
        self.dark_btn.setStyleSheet(f"text-align:left; border:none; padding:2px 0; color:{theme.c('accent')}")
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
        view.setMinimumHeight(180)
        view.setStyleSheet("background: transparent")
        view.setViewportUpdateMode(QChartView.FullViewportUpdate)
        sl.addWidget(view, 1)
        split.addWidget(side)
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
                             "luna asta (tab-ul Contor)</span>")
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
            self.dark_btn.setText(f"🌙  N-a fost lumină în zilele astea? Pune 0 la cele {len(missing)} zile lipsă"
                                  if len(missing) > 1 else "🌙  N-a fost lumină în ziua asta? Pune 0")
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
            self.c_best.set(f"{fmt(values[best])} kWh", f"{best:%d.%m} ({WEEKDAYS[best.weekday()].lower()})")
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
            self.c_cmp.set(f"{'+' if diff >= 0 else '−'}{abs(diff):.0f}%",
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
            f"<b>{WEEKDAYS[d.weekday()]}, {d:%d.%m.%Y}</b><br>"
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


def parse_pasted(text: str) -> list[float | None]:
    """Celulele copiate din Excel, în ordine (rând cu rând). Celulă goală = zi sărită (None)."""
    cells: list[float | None] = []
    for line in text.replace("\r", "").split("\n"):
        for cell in line.split("\t"):
            cells.append(parse_num(cell) if cell.strip() else None)
    while cells and cells[-1] is None:   # Excel adaugă un rând gol la final
        cells.pop()
    while cells and cells[0] is None:
        cells.pop(0)
    return cells


class PasteDialog(QDialog):
    """Mai multe zile deodată: pași explicați + previzualizare înainte de salvare."""

    def __init__(self, repo, start: date, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.values: list[float | None] = []
        self.setWindowTitle("Adaugă mai multe zile din Excel")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        steps = QLabel(
            "<b>1.</b> În Excel, <b>selectează celulele cu producția</b> pe zile — o coloană "
            "(de ex. B2:B31) sau un rând — și apasă <b>Ctrl+C</b>.<br>"
            "<b>2.</b> Alege mai jos <b>ziua căreia îi corespunde prima celulă</b>.<br>"
            "<b>3.</b> Apasă <b>„Lipește din Excel”</b>. Verifică tabelul, apoi <b>Salvează</b>.<br>"
            f"<span style='color:{theme.c('muted')}'>O celulă goală înseamnă că ziua aceea e sărită "
            "(rămâne cum era).</span>")
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.RichText)
        lay.addWidget(steps)

        row = QHBoxLayout()
        row.addWidget(QLabel("Prima celulă este ziua:"))
        self.start = QDateEdit(date_to_qdate(start))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat("dddd, dd.MM.yyyy")
        self.start.dateChanged.connect(lambda _: self._preview())
        row.addWidget(self.start)
        row.addStretch()
        paste = QPushButton("📋  Lipește din Excel  (Ctrl+V)")
        paste.setProperty("primary", True)
        paste.setShortcut("Ctrl+V")
        paste.clicked.connect(self._paste)
        row.addWidget(paste)
        lay.addLayout(row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Ziua", "Valoare nouă (kWh)", "Ce se întâmplă"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        lay.addWidget(self.table, 1)
        self.summary = QLabel("Încă nu ai lipit nimic.")
        self.summary.setObjectName("Muted")
        lay.addWidget(self.summary)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton("Anulează")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Salvează")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(self.save_btn)
        lay.addLayout(btns)

    def _paste(self) -> None:
        values = parse_pasted(QGuiApplication.clipboard().text())
        if not any(v is not None for v in values):
            QMessageBox.information(self, "Lipește", "Nu am găsit numere în ce ai copiat. În Excel selectează "
                                                     "celulele cu kWh și apasă Ctrl+C, apoi încearcă din nou.")
            return
        if len(values) > 366:
            QMessageBox.warning(self, "Lipește", f"Ai copiat {len(values)} celule — prea multe. "
                                                 "Copiază cel mult un an.")
            return
        self.values = values
        self._preview()

    def _rows(self) -> list[tuple[date, float | None]]:
        start = qdate_to_date(self.start.date())
        return [(start + timedelta(days=i), v) for i, v in enumerate(self.values)]

    def _preview(self) -> None:
        rows = self._rows()
        if not rows:
            return
        existing = self.repo.production_between(rows[0][0], rows[-1][0])
        self.table.setRowCount(len(rows))
        new = replaced = skipped = 0
        for i, (d, v) in enumerate(rows):
            self.table.setItem(i, 0, text_item(f"{WEEKDAYS[d.weekday()][:3]}, {d:%d.%m.%Y}"))
            self.table.setItem(i, 1, num_item(v) if v is not None else text_item(""))
            old = existing.get(d)
            if v is None:
                what, color = "sărită (celulă goală)", "muted"
                skipped += 1
            elif old is None:
                what, color = "nouă", "ok_fg"
                new += 1
            elif abs(old[0] - v) < 0.005:
                what, color = "la fel ca acum", "muted"
            else:
                what, color = f"înlocuiește {fmt(old[0])} kWh", "warn_fg"
                replaced += 1
            item = text_item(what)
            item.setForeground(theme.qc(color))
            self.table.setItem(i, 2, item)
        total = sum(v for _, v in rows if v is not None)
        parts = [f"{len(rows)} zile: {rows[0][0]:%d.%m} – {rows[-1][0]:%d.%m.%Y}", f"total {fmt(total)} kWh",
                 f"{new} noi"]
        if replaced:
            parts.append(f"<span style='color:{theme.c('warn_fg')}'>{replaced} înlocuite</span>")
        if skipped:
            parts.append(f"{skipped} sărite")
        self.summary.setText(" • ".join(parts))
        self.save_btn.setEnabled(True)
        self.save_btn.setProperty("primary", True)
        self.save_btn.style().unpolish(self.save_btn)
        self.save_btn.style().polish(self.save_btn)
        self.save_btn.setText(f"Salvează {new + replaced} zile")

    def _save(self) -> None:
        rows = [(d, v) for d, v in self._rows() if v is not None]
        self.repo.upsert_production_many(rows, source="manual", overwrite_manual=True)
        self.accept()
