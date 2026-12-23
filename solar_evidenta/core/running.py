"""Luna în curs: ce arată citirile de până acum, înainte să vină factura.

Factura vine abia luna viitoare, dar contorul se poate citi oricând. Din citiri
aflăm cât s-a consumat / vândut / produs de la începutul lunii și, după ritmul
de până acum, cam cât va fi pe toată luna și cam cât vom plăti / primi.

Început (pentru fiecare cifră):
  ultima citire până la 1 ale lunii inclusiv; dacă nu există, prima citire din
  primele 5 zile ale lunii; pentru consum, în lipsa ei, indexul de sfârșit de pe
  factura lunii trecute (factura se încheie, practic, la sfârșitul lunii).
Sfârșit: ultima citire de după început, până azi.

Ca restul nucleului, modulul nu știe de interfață sau de baza de date.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..models import Invoice, MeterReading, MeterRegister


@dataclass
class RunningValue:
    start: date
    end: date
    start_value: float
    end_value: float
    start_source: str          # „citire” sau „factura din <luna>”

    @property
    def kwh(self) -> float:
        return self.end_value - self.start_value

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def per_day(self) -> float | None:
        return self.kwh / self.days if self.days > 0 else None

    def projected(self, days_in_month: int) -> float | None:
        """Cât ar ieși pe toată luna, la același ritm."""
        return self.per_day * days_in_month if self.per_day is not None else None


@dataclass
class RunningMonth:
    month: str                                 # YYYY-MM
    days_in_month: int
    consumed: RunningValue | None = None       # ⬇ din rețea (1.8.0)
    injected: RunningValue | None = None       # ⬆ în rețea (2.8.0)
    produced: RunningValue | None = None       # ☀ invertor / contor aplicație
    produced_days_kwh: float | None = None     # ☀ suma zilelor, în aceeași perioadă cu „injectat”
    produced_days_count: int = 0
    buy_price: float | None = None             # ultimul tarif de pe factură
    sell_price: float | None = None            # ultimul preț de pe actul de achiziție
    est_cost_lei: float | None = None          # pe toată luna, la ritmul de acum
    est_income_lei: float | None = None
    est_saving_lei: float | None = None
    est_gain_lei: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def self_consumed_kwh(self) -> float | None:
        """Produs − vândut, pe aceeași perioadă (doar dacă se poate compara cinstit)."""
        if self.injected is None:
            return None
        prod = self._produced_over_injected_period()
        return prod - self.injected.kwh if prod is not None else None

    def _produced_over_injected_period(self) -> float | None:
        inj = self.injected
        if inj is None:
            return None
        p = self.produced
        if p is not None and abs((p.start - inj.start).days) <= 1 and abs((p.end - inj.end).days) <= 1:
            return p.kwh
        return self.produced_days_kwh

    @property
    def empty(self) -> bool:
        return self.consumed is None and self.injected is None and self.produced is None


def _month_bounds(month: str) -> tuple[date, date]:
    y, m = int(month[:4]), int(month[5:7])
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - (m == 1):04d}-{(m - 2) % 12 + 1:02d}"


def _window(readings: list[MeterReading], first: date, today: date) -> tuple[MeterReading | None, MeterReading | None]:
    ordered = sorted((r for r in readings if r.read_on <= today), key=lambda r: r.read_on)
    start = next((r for r in reversed(ordered) if r.read_on <= first), None)
    if start is None:
        start = next((r for r in ordered if first < r.read_on <= first + timedelta(days=5)), None)
    end = ordered[-1] if ordered else None
    return start, end


def _last_tariff(invoices: list[Invoice]) -> float | None:
    for inv in sorted(invoices, key=lambda i: i.month, reverse=True):
        priced = [ln.price for ln in inv.lines if ln.price is not None]
        if priced:
            return priced[-1]              # tariful cel mai nou de pe factură
        if inv.buy_price is not None:
            return inv.buy_price
    return None


def _last_sell_price(invoices: list[Invoice]) -> float | None:
    for inv in sorted(invoices, key=lambda i: i.month, reverse=True):
        if inv.sell_price is not None:
            return inv.sell_price
        if inv.injected_kwh and inv.injected_lei:
            return inv.injected_lei / inv.injected_kwh
    return None


def running_month(
    registers: list[MeterRegister],
    readings: list[MeterReading],
    invoices: list[Invoice],
    production: dict[date, float],
    today: date | None = None,
) -> RunningMonth:
    today = today or date.today()
    month = f"{today.year:04d}-{today.month:02d}"
    first, last = _month_bounds(month)
    rm = RunningMonth(month=month, days_in_month=last.day)
    by_reg: dict[int, list[MeterReading]] = {}
    for r in readings:
        by_reg.setdefault(r.register_id, []).append(r)
    code_of = {reg.id: reg.code for reg in registers}
    by_code = {code_of[rid]: rs for rid, rs in by_reg.items() if rid in code_of}

    def value_for(code: str) -> RunningValue | None:
        start, end = _window(by_code.get(code, []), first, today)
        if start is None or end is None or end.read_on <= start.read_on:
            return None
        return RunningValue(start.read_on, end.read_on, start.value, end.value, "citire")

    # ⬇ consum: dacă luna nu are încă citire de început, pornim de la factura de luna trecută
    rm.consumed = value_for("import")
    if rm.consumed is None:
        prev = next((i for i in invoices if i.month == _prev_month(month)), None)
        _, end = _window(by_code.get("import", []), first, today)
        if prev and prev.index_end is not None and end is not None and end.read_on > first \
                and end.value >= prev.index_end:
            rm.consumed = RunningValue(first, end.read_on, prev.index_end, end.value,
                                       "factura de luna trecută")
    rm.injected = value_for("export")
    rm.produced = value_for("inverter") or value_for("production")

    # suma zilelor din aplicație pe perioada vânzării (ca să scădem ce trebuie)
    if rm.injected is not None:
        days = [v for d, v in production.items() if rm.injected.start < d <= rm.injected.end]
        if days:
            rm.produced_days_kwh = round(sum(days), 2)
            rm.produced_days_count = len(days)

    rm.buy_price = _last_tariff(invoices)
    rm.sell_price = _last_sell_price(invoices)

    n = rm.days_in_month
    if rm.consumed is not None and rm.buy_price is not None and rm.consumed.days > 0:
        rm.est_cost_lei = rm.consumed.projected(n) * rm.buy_price
    if rm.injected is not None and rm.sell_price is not None and rm.injected.days > 0:
        rm.est_income_lei = rm.injected.projected(n) * rm.sell_price
    sc = rm.self_consumed_kwh
    if sc is not None and rm.buy_price is not None and rm.injected.days > 0:
        rm.est_saving_lei = sc / rm.injected.days * n * rm.buy_price
    if rm.est_cost_lei is not None or rm.est_income_lei is not None:
        rm.est_gain_lei = (rm.est_income_lei or 0) + (rm.est_saving_lei or 0) - (rm.est_cost_lei or 0)

    # ce lipsește, spus pe față
    if rm.injected is None:
        if by_code.get("export"):
            rm.notes.append("Pentru energia vândută mai trebuie o citire a lui 2.8.0 "
                            "(una la început de lună, una acum).")
        else:
            rm.notes.append("Nu ai încă nicio citire a lui 2.8.0 (energia dată în rețea).")
    if rm.consumed is not None and rm.consumed.start_source != "citire":
        rm.notes.append("Consumul pornește de la indexul de pe factura de luna trecută — aproximativ, "
                        "pentru că factura nu se încheie mereu exact la 1 ale lunii.")
    if rm.buy_price is None:
        rm.notes.append("Fără o factură cu preț nu se pot estima banii.")
    return rm


def describe_difference(values: dict[str, float]) -> str:
    """Text pentru tooltip: cât diferă sursele și de ce e (sau nu e) normal."""
    if len(values) < 2:
        return ""
    lo, hi = min(values.values()), max(values.values())
    diff = hi - lo
    pct = diff / hi * 100 if hi else 0.0
    lines = [f"{k}: {v:,.1f} kWh".replace(",", " ") for k, v in values.items()]
    lines.append(f"Diferență: {diff:,.1f} kWh ({pct:.1f}%)".replace(",", " "))
    return "\n".join(lines)


NORMAL_CAUSES = (
    "De ce pot diferi puțin sursele (e normal până la ~2–3%):\n"
    "• contorul e aparat de facturare; invertorul și aplicația doar estimează;\n"
    "• citirile n-au fost făcute în aceeași zi / oră;\n"
    "• aplicația pierde ore când loggerul n-are internet;\n"
    "• rotunjiri (contorul are zecimale, aplicația nu).\n"
    "Pentru bani contează contorul și factura."
)
