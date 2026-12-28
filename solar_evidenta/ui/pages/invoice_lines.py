"""Rândurile de consum de pe factură (unul sau mai multe tarife în aceeași lună)."""
from __future__ import annotations

import re
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ...core.format import fmt, fmt_exact
from ...models import InvoiceLine
from .. import theme
from ..widgets import NumField

LINE_NAMES = {"start": "Index început", "end": "Index sfârșit", "price": "Tarif"}


def complete_period(text: str, month: str) -> str:
    """Pune anul la datele scrise fără el: „31.10–26.11” -> „31.10.2026–26.11.2026”."""
    year, m = int(month[:4]), int(month[5:7])

    def add(match) -> str:
        dm = int(match.group(2))
        if not 1 <= dm <= 12:
            return match.group(0)
        y = year - 1 if dm - m >= 6 else year + 1 if m - dm >= 6 else year   # peste Anul Nou
        return f"{match.group(1)}.{match.group(2)}.{y}"
    return re.sub(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?![\d]|\.\d)\.?", add, text)


class LinesEditor(QWidget):
    """Rândurile de consum de pe factură. De obicei unul; când tariful se schimbă
    în timpul lunii, factura are mai multe (fiecare cu indexurile și tariful lui)."""
    changed = Signal()

    HEAD = ["Perioada", "Index început", "Index sfârșit", "Tarif (lei/kWh)", "kWh", "Sumă (lei)", ""]

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(4)
        for c, h in enumerate(self.HEAD):
            lbl = QLabel(h)
            lbl.setObjectName("Muted")
            self.grid.addWidget(lbl, 0, c)
        self.grid.setColumnStretch(0, 3)
        for c in (1, 2, 3):
            self.grid.setColumnStretch(c, 2)
        lay.addLayout(self.grid)
        self.add_btn = QPushButton("＋  Încă un rând (tariful s-a schimbat în timpul lunii)")
        self.add_btn.setProperty("link", True)
        self.add_btn.clicked.connect(lambda: self.add_row(focus=True))
        lay.addWidget(self.add_btn)
        self.rows: list[dict] = []
        self.month_getter = lambda: f"{date.today():%Y-%m}"

    def _complete_period(self, field: QLineEdit) -> None:
        full = complete_period(field.text(), self.month_getter())
        if full != field.text():
            field.setText(full)

    def add_row(self, line: InvoiceLine | None = None, focus: bool = False) -> None:
        line = line or InvoiceLine()
        if line.index_start is None and self.rows:  # continuă de unde s-a oprit rândul anterior
            line.index_start = self.rows[-1]["end"].value()
        r = len(self.rows) + 1
        period = QLineEdit(line.period or "")
        period.setPlaceholderText("31.10–26.11")
        period.setToolTip("Poți scrie și fără an (31.10–26.11): anul se pune singur, după luna facturii.")
        period.editingFinished.connect(lambda: self._complete_period(period))
        start, end, price = NumField(), NumField(), NumField()
        start.setValue(line.index_start)
        end.setValue(line.index_end)
        price.setValue(line.price)
        kwh, cost = QLabel("—"), QLabel("—")
        for w in (kwh, cost):
            w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w.setMinimumWidth(56)
        remove = QPushButton("×")
        remove.setFixedWidth(30)
        remove.setProperty("small", True)
        remove.setToolTip("Șterge rândul")
        row = {"period": period, "start": start, "end": end, "price": price, "kwh": kwh, "cost": cost,
               "remove": remove}
        remove.clicked.connect(lambda: self.remove_row(row))
        for c, key in enumerate(["period", "start", "end", "price", "kwh", "cost", "remove"]):
            self.grid.addWidget(row[key], r, c)
        for key in ("start", "end", "price"):
            row[key].textChanged.connect(self._on_change)
        period.textChanged.connect(self._on_change)
        end.textChanged.connect(lambda _t, rw=row: self._chain(rw))
        self.rows.append(row)
        self._update_remove_buttons()
        self._on_change()
        if focus:
            (end if start.value() is not None else start).setFocus()

    def _chain(self, row: dict) -> None:
        """Indexul de sfârșit al unui rând = indexul de început al rândului următor."""
        i = self.rows.index(row)
        if i + 1 < len(self.rows):
            self.rows[i + 1]["start"].setValue(row["end"].value())

    def remove_row(self, row: dict) -> None:
        if len(self.rows) <= 1:
            return
        for w in row.values():
            self._drop(w)
        self.rows.remove(row)
        # re-așază rândurile rămase
        for r, rw in enumerate(self.rows, start=1):
            for c, key in enumerate(["period", "start", "end", "price", "kwh", "cost", "remove"]):
                self.grid.addWidget(rw[key], r, c)
        self._update_remove_buttons()
        self._on_change()

    def _drop(self, w: QWidget) -> None:
        """Scoate un widget din grilă imediat (deleteLater singur îl lasă vizibil până la ștergere)."""
        self.grid.removeWidget(w)
        w.hide()
        w.setParent(None)
        w.deleteLater()

    def _update_remove_buttons(self) -> None:
        for rw in self.rows:
            rw["remove"].setVisible(len(self.rows) > 1)

    def _on_change(self) -> None:
        for rw, ln in zip(self.rows, self.lines(keep_empty=True)):
            rw["kwh"].setText(fmt(ln.kwh, 0) if ln.kwh is not None else "—")
            rw["cost"].setText(fmt(ln.cost) if ln.cost is not None else "—")
            bad = ln.kwh is not None and ln.kwh < 0
            rw["kwh"].setStyleSheet(f"color:{theme.c('warn_fg')}" if bad else "")
        self.changed.emit()

    def set_lines(self, lines: list[InvoiceLine]) -> None:
        while self.rows:
            row = self.rows.pop()
            for w in row.values():
                self._drop(w)
        for ln in lines or [InvoiceLine()]:
            self.add_row(InvoiceLine(ln.index_start, ln.index_end, ln.price, ln.period))

    def lines(self, keep_empty: bool = False) -> list[InvoiceLine]:
        out = []
        for rw in self.rows:
            ln = InvoiceLine(rw["start"].value(), rw["end"].value(), rw["price"].value(),
                             rw["period"].text().strip() or None)
            if keep_empty or any(v is not None for v in (ln.index_start, ln.index_end, ln.price)):
                out.append(ln)
        return out

    def errors(self) -> list[tuple[NumField, str]]:
        """Greșeli care nu lasă factura să fie salvată: (câmpul, ce e greșit)."""
        out = []
        many = len(self.rows) > 1
        for n, rw in enumerate(self.rows, start=1):
            where = f"Rândul {n}, " if many else ""
            wrong = [k for k in LINE_NAMES if rw[k].is_invalid()]
            for k in wrong:
                out.append((rw[k], f"{where}{LINE_NAMES[k]}: „{rw[k].text().strip()}” nu e un număr."))
            if wrong:
                continue
            start, end, price = (rw[k].value() for k in LINE_NAMES)
            if end is not None and start is None:
                out.append((rw["start"], f"{where}Index început: lipsește."))
            elif end is None and many and (start is not None or price is not None):
                out.append((rw["end"], f"{where}Index sfârșit: lipsește. Completează-l sau șterge rândul cu ×."))
            elif end is not None and end < start:
                out.append((rw["end"], f"{where}Index sfârșit ({fmt_exact(end)}) e mai mic decât indexul de început "
                                       f"({fmt_exact(start)})."))
        return out

    def warnings(self) -> list[str]:
        """Lucruri neobișnuite: se poate salva, dar întrebăm."""
        out = []
        many = len(self.rows) > 1
        for n, rw in enumerate(self.rows, start=1):
            where = f"Rândul {n}: " if many else ""
            start, end, price = (rw[k].value() for k in LINE_NAMES)
            if end is None and not many and (start is not None or price is not None):
                out.append("Lipsește indexul de sfârșit, deci energia cumpărată (index și tarif) NU se salvează.")
            if start is not None and end is not None:
                if price is None:
                    out.append(f"{where}lipsește tariful, deci nu se știe cât ați plătit.")
                if end - start > 5000:
                    out.append(f"{where}consum foarte mare, {fmt(end - start, 0)} kWh. Verifică indexurile "
                               "(9.007 se citește „nouă virgulă…”; scrie 9007).")
            if price is not None and not 0.1 <= price <= 20:
                out.append(f"{where}tarif neobișnuit, {fmt_exact(price)} lei/kWh.")
        return out

    def clear_marks(self) -> None:
        for rw in self.rows:
            for k in LINE_NAMES:
                rw[k].mark(rw[k].is_invalid())

    def focus_end(self) -> None:
        if self.rows:
            self.rows[-1]["end"].setFocus()
