"""Tab „Contor”: aici se notează cifrele citite o dată pe lună.

Din ele aplicația calculează cât s-a consumat / vândut / produs în fiecare lună
și le compară cu factura și cu aplicația Solarman.

* sus: ce e tab-ul + când a fost ultima citire
* mijloc: câte un card pentru fiecare cifră de citit; același formular corectează o citire veche
* jos: „Citirile introduse” (un rând pe zi; clic pe rând = corectezi) și „Comparație pe luni”
"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSplitter, QTableWidget, QTabWidget, QVBoxLayout, QWidget)

from ..config import MONTHS_RO
from ..core.calculations import month_key, summarize_from_repo
from ..core.running import NORMAL_CAUSES, describe_difference, running_month
from ..models import MeterReading
from . import theme
from .common import NumField, confirm, date_to_qdate, fmt, num_item, qdate_to_date, text_item

KINDS = {
    "import": "Consum din rețea",
    "export": "Injectat în rețea",
    "production": "Producție panouri",
    "other": "Altceva",
}
ICONS = {"import": "⬇", "export": "⬆", "production": "☀", "other": "•"}
HELP = {
    "import": "Pe ecranul contorului: codul 1.8.0 (A+).\nEnergia luată din rețea.",
    "export": "Pe ecranul contorului: codul 2.8.0 (A−).\nEnergia dată în rețea.",
    "production": "Din aplicația Solarman: producția totală\n(„Total”), nu cea de azi.",
    "other": "",
}
SOURCE = {"production": "Din aplicația Solarman"}
# după codul registrului (au prioritate față de tip)
HELP_BY_CODE = {
    "inverter": "Pe ecranul invertorului: apasă ˅ până apare\n„Total: … kWh” (nu „Today”).",
}
SOURCE_BY_CODE = {"inverter": "De pe ecranul invertorului"}


def fmt_reading(v: float) -> str:
    """Citirile se afișează cum apar pe ecran: cu zecimale doar dacă au."""
    return fmt(v, 0 if float(v).is_integer() else 3)


class RegisterCard(QFrame):
    """Un card pentru o cifră de citit: citirea dinainte, câmpul, diferența."""

    def __init__(self, reg, readings: list[MeterReading]):
        super().__init__()
        self.reg, self.readings = reg, readings      # citirile acestui registru, în ordinea datei
        self.when, self.editing = date.today(), None
        self.last: MeterReading | None = None
        self.next: MeterReading | None = None
        self.setObjectName("Card")
        self.setStyleSheet(f"QFrame#Card {{ border-top: 3px solid {theme.c(self._color())}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(4)
        title = QLabel(f"{ICONS.get(reg.kind, '•')}  {reg.name}")
        f = QFont(title.font())
        f.setBold(True)
        f.setPointSize(f.pointSize() + 1)
        title.setFont(f)
        lay.addWidget(title)
        src = QLabel(SOURCE_BY_CODE.get(reg.code) or SOURCE.get(reg.kind, "De pe contorul electric"))
        src.setObjectName("CardSub")
        lay.addWidget(src)
        help_text = HELP_BY_CODE.get(reg.code) or HELP.get(reg.kind)
        if help_text:
            hl = QLabel(help_text)
            hl.setObjectName("Muted")
            hl.setWordWrap(True)
            lay.addWidget(hl)
        lay.addSpacing(4)
        self.last_label = QLabel()
        lay.addWidget(self.last_label)
        self.field = NumField("scrie cifra de acum")
        big = QFont(self.field.font())
        big.setPointSize(big.pointSize() + 4)
        self.field.setFont(big)
        self.field.setMinimumHeight(38)
        self.field.textChanged.connect(self.update_diff)
        lay.addWidget(self.field)
        self.diff = QLabel(" ")
        self.diff.setWordWrap(True)
        lay.addWidget(self.diff)
        lay.addStretch()

    def _color(self) -> str:
        return {"import": "consumed", "export": "injected", "production": "produced"}.get(self.reg.kind, "accent")

    def set_context(self, when: date, editing: date | None) -> None:
        """Data aleasă sus + ziua care se corectează (None = citire nouă)."""
        self.when, self.editing = when, editing
        others = [r for r in self.readings if r.read_on not in (when, editing)]
        self.last = next((r for r in reversed(others) if r.read_on < when), None)
        self.next = next((r for r in others if r.read_on > when), None)
        label = "Citirea dinainte" if self.next or editing else "Ultima citire"
        self.last_label.setText(f"{label}: <b>{fmt_reading(self.last.value)}</b> pe {self.last.read_on:%d.%m.%Y}"
                                if self.last else "Nicio citire înainte")
        self.update_diff()

    def problem(self) -> str | None:
        v = self.field.value()
        if v is None:
            return None
        if self.last and v < self.last.value:
            return f"mai mic decât citirea din {self.last.read_on:%d.%m.%Y} ({fmt_reading(self.last.value)})"
        if self.next and v > self.next.value:
            return f"mai mare decât citirea din {self.next.read_on:%d.%m.%Y} ({fmt_reading(self.next.value)})"
        return None

    def update_diff(self) -> None:
        v = self.field.value()
        text, color = " ", "muted"
        problem = self.problem()
        if v is None:
            if self.editing and any(r.read_on == self.editing for r in self.readings) and not self.field.text().strip():
                text, color = "Câmp golit: cifra se șterge la salvare", "warn_fg"
        elif problem:
            text, color = f"⚠ E {problem} — verifică", "warn_fg"
        elif self.last:
            delta, days = v - self.last.value, (self.when - self.last.read_on).days
            per_day = f", adică {fmt(delta / days, 1)} kWh/zi" if days > 0 else ""
            text, color = f"= <b>+{fmt(delta, 0)} kWh</b> în {days} zile{per_day}", "ok_fg"
        self.diff.setText(text)
        self.diff.setStyleSheet(f"color:{theme.c(color)}")


def index_at_start(readings, first: date, days: int = 3):
    """Indexul la începutul lunii: citirea cea mai apropiată de 1 ale lunii (± câteva zile)."""
    near = [rd for rd in readings if abs((rd.read_on - first).days) <= days]
    if not near:
        return None, None
    rd = min(near, key=lambda x: (abs((x.read_on - first).days), x.read_on > first))
    return rd.value, f"citit pe {rd.read_on:%d.%m.%Y}"


class MeterTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.cards: list[RegisterCard] = []
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- ce e aici + starea citirilor
        intro = QFrame()
        intro.setObjectName("Card")
        il = QHBoxLayout(intro)
        il.setContentsMargins(16, 10, 16, 10)
        text = QLabel(
            "<b>Ce e aici:</b> o dată pe lună (ideal pe 1) notezi cifrele de pe contorul electric "
            "și producția totală din aplicația Solarman. Din diferența dintre două citiri aplicația află "
            "<b>cât s-a consumat, vândut și produs</b> în lună și <b>verifică factura</b>.")
        text.setWordWrap(True)
        il.addWidget(text, 1)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        il.addWidget(self.status)
        root.addWidget(intro)

        split = QSplitter(Qt.Vertical)

        # --- citire nouă
        entry = QWidget()
        el = QVBoxLayout(entry)
        el.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        h = self.title = QLabel("Citire nouă")
        hf = QFont(h.font())
        hf.setBold(True)
        hf.setPointSize(hf.pointSize() + 2)
        h.setFont(hf)
        bar.addWidget(h)
        bar.addSpacing(16)
        bar.addWidget(QLabel("din data:"))
        self.date = QDateEdit(date_to_qdate(date.today()))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        self.date.dateChanged.connect(self._date_changed)
        bar.addWidget(self.date)
        bar.addStretch()
        guide_btn = QPushButton("📖  Cum citesc contorul")
        guide_btn.setToolTip("Ce înseamnă codurile de pe ecranul contorului (1.8.0, 2.8.0, F.F.0 …)")
        guide_btn.clicked.connect(lambda: MeterGuideDialog(self).exec())
        bar.addWidget(guide_btn)
        reg_btn = QPushButton("⚙  Ce se citește…")
        reg_btn.setToolTip("Adaugă, redenumește sau ascunde cifrele de citit")
        reg_btn.clicked.connect(self._edit_registers)
        bar.addWidget(reg_btn)
        el.addLayout(bar)
        # spune clar dacă adaugi sau corectezi și confirmă salvarea
        self.mode_label = QLabel()
        self.mode_label.setTextFormat(Qt.RichText)
        self.mode_label.setWordWrap(True)
        el.addWidget(self.mode_label)
        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(10)
        el.addLayout(self.cards_row)
        save_row = QHBoxLayout()
        self.note = QLineEdit()
        self.note.setPlaceholderText("Notă (opțional), de ex. „citit de mama la 9:00”")
        save_row.addWidget(self.note, 1)
        self.note.textEdited.connect(self._edited)
        self.del_btn = QPushButton("🗑  Șterge citirea")
        self.del_btn.clicked.connect(lambda: self._delete_day(self._editing))
        self.cancel_btn = QPushButton("Renunță la corectare")
        self.cancel_btn.clicked.connect(self._cancel_edit)
        self.save_btn = QPushButton()
        self.save_btn.setProperty("primary", True)
        self.save_btn.clicked.connect(self._save)
        for w in (self.del_btn, self.cancel_btn, self.save_btn):
            save_row.addWidget(w)
        el.addLayout(save_row)
        split.addWidget(entry)

        self.lower = QTabWidget()
        # --- citirile introduse: un rând pe zi
        entered = QWidget()
        rl0 = QVBoxLayout(entered)
        rl0.setContentsMargins(0, 8, 0, 0)
        tip = QLabel("Fiecare rând e o zi în care s-a citit contorul. <b>Apasă pe un rând ca să-l corectezi</b> — "
                     "cifrele apar sus, în formular. Sub fiecare cifră: cu cât a crescut de la citirea dinainte.")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        rl0.addWidget(tip)
        self.days_table = QTableWidget(0, 0)
        self.days_table.verticalHeader().hide()
        self.days_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.days_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.days_table.setSelectionMode(QTableWidget.NoSelection)
        self.days_table.setFocusPolicy(Qt.NoFocus)
        self.days_table.viewport().setCursor(Qt.PointingHandCursor)
        self.days_table.cellClicked.connect(lambda r, _c: self._edit_day(self._days[r]))
        rl0.addWidget(self.days_table, 1)
        self.lower.addTab(entered, "📋  Citirile introduse")

        # --- rezultat pe luni
        hist = QWidget()
        hl = QVBoxLayout(hist)
        hl.setContentsMargins(0, 8, 0, 0)
        # luna în curs: ce arată citirile de până acum, înainte de factură
        self.running = QFrame()
        self.running.setObjectName("Card")
        rl = QVBoxLayout(self.running)
        rl.setContentsMargins(16, 10, 16, 10)
        self.running_label = QLabel()
        self.running_label.setWordWrap(True)
        self.running_label.setTextFormat(Qt.RichText)
        rl.addWidget(self.running_label)
        hl.addWidget(self.running)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels([
            "Luna",
            "⬇ Index 1.8.0\nla începutul lunii", "⬆ Index 2.8.0\nla începutul lunii",
            "⬇ Consum\ncontor (kWh)", "⬇ Consum\nfactură (kWh)",
            "⬆ Vândut\ncontor (kWh)", "⬆ Vândut\nfactură (kWh)",
            "☀ Producție\ninvertor", "☀ Producție\ncontor aplicație", "☀ Producție\nsuma zilelor",
        ])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setAlternatingRowColors(True)
        hl.addWidget(self.table, 1)
        legend = QLabel("Fiecare cifră = diferența dintre citirea de la începutul lunii și cea de la "
                        "începutul lunii următoare. Verde = sursele se potrivesc, portocaliu = diferă mai "
                        "mult decât toleranța din Setări. Ține mouse-ul pe celulă ca să vezi cu cât și de ce.")
        legend.setObjectName("Muted")
        legend.setWordWrap(True)
        hl.addWidget(legend)
        self.lower.addTab(hist, "📊  Comparație pe luni (contor, factură, aplicație)")
        split.addWidget(self.lower)
        split.setSizes([310, 440])
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        # starea formularului
        self._days: list[date] = []
        self._editing: date | None = None    # ziua corectată; None = citire nouă
        self._dirty = False                  # ceva scris și nesalvat
        self._filling = False
        self._saved_msg = ""

    # --- formularul (carduri) ------------------------------------------------
    def _registers_sorted(self, only_active: bool) -> list:
        return sorted(self.repo.registers(only_active=only_active),
                      key=lambda r: (r.kind == "production", r.sort))

    def _build_cards(self, readings) -> None:
        """Reface cardurile; ce era scris și nesalvat rămâne."""
        texts = {c.reg.id: c.field.text() for c in self.cards} if self._dirty else None
        while self.cards_row.count():
            w = self.cards_row.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.cards = []
        self._filling = True
        for reg in self._registers_sorted(only_active=True):
            mine = [r for r in readings if r.register_id == reg.id]
            card = RegisterCard(reg, mine)
            if texts is not None:
                card.field.setText(texts.get(reg.id, ""))
            elif self._editing:
                card.field.setValue(next((r.value for r in mine if r.read_on == self._editing), None))
            card.field.textChanged.connect(self._edited)
            self.cards_row.addWidget(card, 1)
            self.cards.append(card)
        self._filling = False
        self._update_mode()

    def _when(self) -> date:
        return qdate_to_date(self.date.date())

    def _edited(self, *_args) -> None:
        if not self._filling:
            self._saved_msg = ""
            self._dirty = self._editing is not None or any(c.field.text().strip() for c in self.cards)
            self._update_mode()

    def _date_changed(self, _d) -> None:
        if self._filling:
            return
        self._saved_msg = ""
        if self._editing is not None:
            self._dirty = True
        elif not self._dirty and self._when() in self._days:
            self._load(self._when())        # ziua are deja citire: o deschidem
            return
        self._update_mode()

    def _update_mode(self) -> None:
        when, ed = self._when(), self._editing
        for c in self.cards:
            c.set_context(when, ed)
        warn = theme.c("warn_fg")
        exists = when in self._days and when != ed
        color = theme.c("injected")
        if ed is not None:
            self.title.setText("Corectare")
            text = f"✏️ &nbsp;Corectezi citirea din <b>{ed:%d.%m.%Y}</b>"
            if when != ed:
                text += f" → se mută pe <b>{when:%d.%m.%Y}</b>"
            if self._dirty:
                text += f" — <span style='color:{warn}'>modificări nesalvate</span>"
            color = theme.c("accent")
        else:
            self.title.setText("Citire nouă")
            text = (f"✓ &nbsp;<span style='color:{theme.c('ok_fg')}'>{self._saved_msg}</span>" if self._saved_msg else
                    f"🆕 &nbsp;Adaugi o citire nouă pentru <b>{when:%d.%m.%Y}</b>. Completează doar ce ai citit.")
        if exists and not self._saved_msg:
            text += (f"<br><span style='color:{warn}'>⚠ Pe {when:%d.%m.%Y} există deja o citire: "
                     "cifrele scrise aici le înlocuiesc pe cele de acolo.</span>")
        self.mode_label.setText(text)
        self.mode_label.setStyleSheet(f"background:{theme.c('header')}; border-left:4px solid {color}; "
                                      "border-radius:4px; padding:7px 10px;")
        self.save_btn.setText("💾  Salvează modificările" if ed else "💾  Salvează citirea")
        self.del_btn.setVisible(ed is not None)
        self.cancel_btn.setVisible(ed is not None)

    def _discard_ok(self) -> bool:
        return not self._dirty or confirm(self, "Modificări nesalvate",
                                          "Ai cifre scrise și nesalvate. Renunți la ele?")

    def _set_date(self, d: date) -> None:
        self._filling = True
        self.date.setDate(date_to_qdate(d))
        self._filling = False

    def _load(self, day: date | None) -> None:
        """Pune în formular citirea dintr-o zi (None = formular gol, pentru azi)."""
        self._editing, self._dirty = day, False
        readings = self.repo.readings()
        self._set_date(day or date.today())
        self.note.setText(next((r.note for r in readings if r.read_on == day and r.note), "") if day else "")
        self._build_cards(readings)
        self._fill_days(readings)

    def _edit_day(self, day: date) -> None:
        if day == self._editing or not self._discard_ok():
            return
        self._saved_msg = ""
        self._load(day)
        if self.cards:
            self.cards[0].field.setFocus()
            self.cards[0].field.selectAll()

    def _cancel_edit(self) -> None:
        if self._discard_ok():
            self._load(None)

    def _save(self) -> None:
        when, ed = self._when(), self._editing
        bad = [c.reg.name for c in self.cards if c.field.text().strip() and c.field.value() is None]
        if bad:
            QMessageBox.warning(self, "Contor", "Nu e un număr la: " + ", ".join(bad))
            return
        values = {c.reg.id: c.field.value() for c in self.cards}
        if all(v is None for v in values.values()):
            QMessageBox.information(self, "Contor", "Scrie cel puțin o cifră într-unul din carduri."
                                    + (" Ca să ștergi citirea, apasă „Șterge citirea”." if ed else ""))
            return
        asks = [f"„{c.reg.name}” e {c.problem()}." for c in self.cards if c.problem()]
        if when in self._days and when != ed:
            asks.append(f"Pe {when:%d.%m.%Y} există deja o citire; cifrele scrise acum le înlocuiesc pe cele de acolo.")
        if when > date.today():
            asks.append(f"Data {when:%d.%m.%Y} e în viitor.")
        if asks and not confirm(self, "Verifică", "\n\n".join(asks) + "\n\nSalvez totuși?"):
            return
        self.repo.save_reading_set(when, values, self.note.text().strip() or None, old_date=ed)
        self._saved_msg = f"Am salvat citirea din <b>{when:%d.%m.%Y}</b>. O vezi jos, în listă."
        self._load(None)
        self.lower.setCurrentIndex(0)
        self.data_changed.emit()

    def _delete_day(self, day: date | None) -> None:
        if day is None:
            return
        n = sum(r.read_on == day for r in self.repo.readings())
        what = "cifra citită" if n == 1 else f"toate cele {n} cifre citite"
        if not confirm(self, "Șterge citirea", f"Ștergi {what} pe {day:%d.%m.%Y}?"):
            return
        self.repo.delete_readings_on(day)
        self._saved_msg = f"Am șters citirea din <b>{day:%d.%m.%Y}</b>."
        self._load(None)
        self.data_changed.emit()

    def _fill_days(self, readings) -> None:
        """Lista citirilor: un rând pe zi, câte o coloană pentru fiecare cifră."""
        used = {r.register_id for r in readings}
        regs = [r for r in self._registers_sorted(only_active=False) if r.active or r.id in used]
        by_day: dict[date, dict[int, MeterReading]] = {}
        prev: dict[int, MeterReading] = {}
        before: dict[tuple, MeterReading] = {}
        for r in readings:
            by_day.setdefault(r.read_on, {})[r.register_id] = r
            if r.register_id in prev:
                before[(r.read_on, r.register_id)] = prev[r.register_id]
            prev[r.register_id] = r
        self._days = sorted(by_day, reverse=True)
        t = self.days_table
        t.setColumnCount(len(regs) + 3)
        t.setHorizontalHeaderLabels(["Data"] + [f"{ICONS.get(r.kind, '•')} {r.name.replace(' (', chr(10) + '(', 1)}"
                                                for r in regs] + ["Notă", ""])
        head = t.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Stretch)
        head.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        head.setSectionResizeMode(len(regs) + 2, QHeaderView.ResizeToContents)
        t.setRowCount(len(self._days))
        bold = QFont(t.font())
        bold.setBold(True)
        for i, day in enumerate(self._days):
            cells = by_day[day]
            current = day == self._editing
            d = text_item(f"{'✏️ ' if current else ''}{day:%d.%m.%Y}")
            d.setFont(bold)
            items = [d]
            for reg in regs:
                r = cells.get(reg.id)
                old = before.get((day, reg.id))
                item = text_item("—" if r is None else fmt_reading(r.value))
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if r is None:
                    item.setForeground(theme.qc("muted"))
                elif old:
                    delta = r.value - old.value
                    item.setText(f"{fmt_reading(r.value)}\n{'+' if delta >= 0 else '−'}{fmt(abs(delta), 0)} kWh")
                    item.setToolTip(f"Față de {old.read_on:%d.%m.%Y}: {fmt_reading(old.value)}")
                    if delta < 0:
                        item.setBackground(theme.qc("warn_bg"))
                        item.setForeground(theme.qc("warn_fg"))
                        item.setToolTip(f"⚠ Mai mic decât citirea din {old.read_on:%d.%m.%Y} "
                                        f"({fmt_reading(old.value)}). Una dintre cifre e greșită.")
                items.append(item)
            note = text_item(" / ".join(dict.fromkeys(r.note for r in cells.values() if r.note)))
            note.setToolTip(note.text())
            items.append(note)
            for c, item in enumerate(items):
                if current:
                    item.setBackground(theme.qc("selected_row"))
                t.setItem(i, c, item)
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(6, 2, 6, 2)
            fix = QPushButton("✏️ Corectează")
            fix.clicked.connect(lambda _=False, x=day: self._edit_day(x))
            rm = QPushButton("🗑")
            rm.setToolTip("Șterge citirea din ziua asta")
            rm.clicked.connect(lambda _=False, x=day: self._delete_day(x))
            bl.addWidget(fix)
            bl.addWidget(rm)
            t.setCellWidget(i, len(regs) + 2, box)
            t.setRowHeight(i, 46)

    # --- stare + tabel pe luni ---------------------------------------------
    def refresh(self) -> None:
        readings = self.repo.readings()
        if self._editing and not any(r.read_on == self._editing for r in readings):
            self._editing, self._dirty = None, False     # a fost ștearsă din altă parte
        self._fill_days(readings)
        self._build_cards(readings)
        if readings:
            last = max(r.read_on for r in readings)
            days = (date.today() - last).days
            nxt = date(last.year + (last.month == 12), last.month % 12 + 1, 1)
            late = date.today() > nxt + timedelta(days=5)
            color = theme.c("warn_fg" if late else "muted")
            self.status.setText(f"Ultima citire: <b>{last:%d.%m.%Y}</b> (acum {days} zile)<br>"
                                f"<span style='color:{color}'>Următoarea: {nxt:%d.%m.%Y}"
                                f"{' — întârziată' if late else ''}</span>")
        else:
            self.status.setText("Încă nu ai nicio citire.")
        self._fill_running(readings)
        self._fill_months(readings)

    def _fill_running(self, readings) -> None:
        today = date.today()
        first = date(today.year, today.month, 1)
        prod = {d: v for d, (v, _s) in self.repo.production_between(first, today).items()}
        rm = running_month(self.repo.registers(), readings, self.repo.invoices(), prod, today)
        self.running.setVisible(not rm.empty)
        if rm.empty:
            return
        n = rm.days_in_month
        muted = theme.c("muted")

        def row(icon, name, v, extra=""):
            if v is None:
                return f"<tr><td>{icon} {name}</td><td colspan=2 style='color:{muted}'>—</td></tr>"
            proj = v.projected(n)
            rate = (f"{fmt(v.per_day, 1)} kWh/zi → <b>~{fmt(proj, 0)} kWh</b> pe toată luna"
                    if proj is not None else "")
            return (f"<tr><td>{icon} {name}</td>"
                    f"<td align=right><b>{fmt(v.kwh, 0)} kWh</b></td>"
                    f"<td style='color:{muted}'>&nbsp;&nbsp;{v.start:%d.%m} → {v.end:%d.%m} "
                    f"({v.days} zile){extra}</td><td>&nbsp;&nbsp;{rate}</td></tr>")

        sc = rm.self_consumed_kwh
        rows = [row("⬇", "Luat din rețea", rm.consumed),
                row("⬆", "Dat în rețea", rm.injected),
                row("☀", "Produs de panouri", rm.produced)]
        if rm.produced is None and rm.produced_days_kwh is not None and rm.injected is not None:
            rows.append(f"<tr><td>☀ Produs (aplicație, zile)</td><td align=right><b>"
                        f"{fmt(rm.produced_days_kwh, 0)} kWh</b></td><td style='color:{muted}'>&nbsp;&nbsp;"
                        f"{rm.produced_days_count} zile cu date</td><td></td></tr>")
        if sc is not None:
            rows.append(f"<tr><td>🏠 Folosit direct în casă</td><td align=right><b>{fmt(sc, 0)} kWh</b>"
                        f"</td><td style='color:{muted}'>&nbsp;&nbsp;produs − dat în rețea</td><td></td></tr>")
        money = []
        if rm.est_cost_lei is not None:
            money.append(f"plătim ~<b>{fmt(rm.est_cost_lei, 0)} lei</b> (× {fmt(rm.buy_price, 2)})")
        if rm.est_income_lei is not None:
            money.append(f"primim ~<b>{fmt(rm.est_income_lei, 0)} lei</b> (× {fmt(rm.sell_price, 2)})")
        if rm.est_saving_lei is not None:
            money.append(f"economisim ~<b>{fmt(rm.est_saving_lei, 0)} lei</b>")
        html = (f"<b>Luna în curs — {MONTHS_RO[today.month - 1].lower()} {today.year}</b> "
                f"<span style='color:{muted}'>(din citirile de până acum, înainte de factură)</span>"
                f"<table cellspacing=2 style='margin-top:4px'>{''.join(rows)}</table>")
        if money:
            html += "<div style='margin-top:4px'>Estimare pe toată luna: " + ", ".join(money)
            if rm.est_gain_lei is not None and rm.est_income_lei is not None:
                color = theme.c("ok_fg" if rm.est_gain_lei >= 0 else "warn_fg")
                html += (f" → ieșim în plus ~<b style='color:{color}'>{fmt(rm.est_gain_lei, 0)} lei</b>")
            html += "</div>"
        if rm.notes:
            html += f"<div style='color:{muted}; margin-top:4px'>" + "<br>".join("ⓘ " + x for x in rm.notes) + "</div>"
        self.running_label.setText(html)

    def _fill_months(self, readings) -> None:
        if not readings:
            self.table.setRowCount(0)
            return
        first = min(r.read_on for r in readings)
        months, cur = [], date(first.year, first.month, 1)
        today = date.today()
        while cur <= today:
            months.append(month_key(cur))
            cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        rows = [s for s in summarize_from_repo(self.repo, months) if s.meter_deltas or s.invoice]
        rows.reverse()
        self.table.setRowCount(len(rows))
        groups = [("consumed", ["Contor (consum)", "Factură"]),
                  ("injected", ["Contor (injectat)", "Factură"]),
                  ("produced", ["Invertor (Total)", "Aplicație (contor total)", "Aplicație (suma zilelor)"])]
        regs = {reg.code: reg.id for reg in self.repo.registers()}
        by_reg: dict[int, list] = {}
        for rd in readings:
            by_reg.setdefault(rd.register_id, []).append(rd)
        for r, s in enumerate(rows):
            self.table.setItem(r, 0, text_item(f"{MONTHS_RO[s.month_no - 1]} {s.year}"))
            first = date(s.year, s.month_no, 1)
            for c, code in ((1, "import"), (2, "export")):
                value, src = index_at_start(by_reg.get(regs.get(code), []), first)
                if value is None and code == "import" and s.invoice and s.invoice.index_start is not None:
                    value, src = s.invoice.index_start, "de pe factura lunii"
                item = num_item(value, 0 if value is None or float(value).is_integer() else 1)
                if src:
                    item.setToolTip(f"Index la începutul lunii: {fmt_reading(value)} ({src})")
                self.table.setItem(r, c, item)
            col = 3
            for key, labels in groups:
                vals = s.sources.get(key, {})
                for label in labels:
                    item = num_item(vals.get(label), 0)
                    if key in s.mismatches and label in vals:
                        item.setBackground(theme.qc("diff_bg"))
                        item.setToolTip("⚠ Diferă mai mult decât toleranța din Setări\n\n"
                                        + describe_difference(vals) + "\n\n" + NORMAL_CAUSES)
                    elif len(vals) >= 2 and label in vals:
                        item.setForeground(theme.qc("ok_fg"))
                        item.setToolTip("✓ Se potrivește (în toleranța din Setări)\n\n"
                                        + describe_difference(vals))
                    self.table.setItem(r, col, item)
                    col += 1

    def _edit_registers(self) -> None:
        if RegistersDialog(self.repo, self).exec():
            self.refresh()
            self.data_changed.emit()


class RegistersDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Ce se citește")
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Tipul spune aplicației cum să folosească registrul în calcule "
                             "și în verificarea facturii."))
        self.rows: list[tuple] = []
        self.grid = QGridLayout()
        for c, h in enumerate(["Nume", "Tip", "Activ"]):
            self.grid.addWidget(QLabel(f"<b>{h}</b>"), 0, c)
        for reg in repo.registers():
            self._add_row(reg)
        lay.addLayout(self.grid)

        add_box = QGroupBox("Registru nou")
        form = QFormLayout(add_box)
        self.new_name = QLineEdit()
        self.new_kind = QComboBox()
        for k, v in KINDS.items():
            self.new_kind.addItem(v, k)
        add_btn = QPushButton("Adaugă")
        add_btn.clicked.connect(self._add)
        form.addRow("Nume:", self.new_name)
        form.addRow("Tip:", self.new_kind)
        form.addRow("", add_btn)
        lay.addWidget(add_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _add_row(self, reg) -> None:
        r = len(self.rows) + 1
        name = QLineEdit(reg.name)
        kind = QComboBox()
        for k, v in KINDS.items():
            kind.addItem(v, k)
        kind.setCurrentIndex(list(KINDS).index(reg.kind))
        active = QCheckBox()
        active.setChecked(reg.active)
        self.grid.addWidget(name, r, 0)
        self.grid.addWidget(kind, r, 1)
        self.grid.addWidget(active, r, 2)
        self.rows.append((reg, name, kind, active))

    def _add(self) -> None:
        name = self.new_name.text().strip()
        if not name:
            return
        rid = self.repo.add_register(name, self.new_kind.currentData())
        self._add_row(next(r for r in self.repo.registers() if r.id == rid))
        self.new_name.clear()

    def _save(self) -> None:
        for reg, name, kind, active in self.rows:
            reg.name = name.text().strip() or reg.name
            reg.kind = kind.currentData()
            reg.active = active.isChecked()
            self.repo.update_register(reg)
        self.accept()


GUIDE_HTML = """
<h3>Contorul RED-Nord (LUNA LUN23, import-export)</h3>
<p>Ecranul trece singur prin valori, câte câteva secunde fiecare. Dacă vrei să treci mai repede,
apasă scurt <b>butonul albastru</b>. Codul e sus, în stânga; cifra, mare, dedesubt.</p>
<table cellspacing=0 cellpadding=5 border=1 style='border-collapse:collapse'>
<tr><th>Cod</th><th>Ce e</th><th>Se notează?</th></tr>
<tr><td><b>1.8.0</b></td><td>Total energie <b>luată din rețea</b> (consum, A+)</td><td>✅ la „Consum din rețea”</td></tr>
<tr><td><b>2.8.0</b></td><td>Total energie <b>dată în rețea</b> (vândută, A−)</td><td>✅ la „Injectat în rețea”</td></tr>
<tr><td>1.8.1 / 1.8.2</td><td>Consumul pe tarife (zi / noapte), dacă apar</td><td>nu e nevoie</td></tr>
<tr><td>0.9.1</td><td>Ora din contor</td><td>nu</td></tr>
<tr><td>0.9.2</td><td>Data din contor</td><td>nu</td></tr>
<tr><td>F.F.0</td><td>Registrul de erori. Normal: <b>00000000</b></td><td>doar dacă e altceva — fă o poză</td></tr>
</table>
<p><b>Simboluri:</b> „T1/T2” = tariful activ acum; „L1 L2 L3” = cele trei faze sunt prezente
(dacă una lipsește sau clipește, merită anunțat RED-Nord).</p>
<p><b>Zecimale:</b> scrie cifra cu tot cu zecimale, ca pe ecran (de ex. <i>9760,718</i>) —
aplicația acceptă virgulă sau punct.</p>
<h3>Invertorul (Sofar)</h3>
<p>Apasă <b>˅</b> până apare <b>„Total: … kWh”</b> (nu „Today”) și scrie cifra la „Total invertor”.</p>
<h3>Sfaturi</h3>
<ul>
<li>Citește ideal <b>pe 1 ale lunii</b>, contorul și invertorul în aceeași zi — așa comparațiile ies curate.</li>
<li>Fă și o poză ecranului: dacă ceva nu se potrivește la factură, ai dovada.</li>
<li>Nu deschide cutia sigilată și nu rupe plomba — e interzis și periculos.</li>
<li>Diferențe mici (1–3%) între contor, invertor și aplicație sunt normale; pentru bani contează contorul și factura.</li>
</ul>
"""


class MeterGuideDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cum citesc contorul")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        from PySide6.QtWidgets import QTextBrowser
        text = QTextBrowser()
        text.setHtml(GUIDE_HTML)
        lay.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Închide")
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
