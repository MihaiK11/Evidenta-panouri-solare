"""Ce e de făcut acum: factura, actul de achiziție, citirea contorului, zilele de producție.

Fiecare lucru știe pe ce pagină se rezolvă. Lista goală = totul e la zi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..models import Invoice, MeterReading
from .format import days_text, month_label
from .periods import month_range, shift

ACT_DAY = 20          # actul de achiziție vine pe la mijlocul lunii următoare
LOOK_BACK_DAYS = 60   # zile de producție verificate în urmă


@dataclass
class Todo:
    page: str         # invoices | meter | production
    text: str
    month: str | None = None


def todo(invoices: list[Invoice], readings: list[MeterReading], production_days: set[date],
         today: date | None = None) -> list[Todo]:
    today = today or date.today()
    this_month = f"{today:%Y-%m}"
    by_month = {i.month: i for i in invoices}
    out: list[Todo] = []

    # facturi: de la prima introdusă până luna trecută
    if by_month:
        missing = [m for m in month_range(min(by_month), shift(this_month, -1)) if m not in by_month]
        if len(missing) == 1:
            out.append(Todo("invoices", f"Factura pe {month_label(missing[0]).lower()}", missing[0]))
        elif missing:
            out.append(Todo("invoices", f"{len(missing)} facturi lipsă, prima pe "
                                        f"{month_label(missing[0]).lower()}", missing[0]))

    # actul de achiziție: ultimele 3 luni care au factură, dar nu și energia vândută
    for back in (3, 2, 1):
        month = shift(this_month, -back)
        inv = by_month.get(month)
        if inv and inv.injected_kwh is None and inv.injected_lei is None and (back > 1 or today.day >= ACT_DAY):
            out.append(Todo("invoices", f"Energia vândută (actul) pe {month_label(month).lower()}", month))

    # contorul: o citire pe lună, în jurul lui 1
    first = today.replace(day=1)
    if readings and max(r.read_on for r in readings) < first - timedelta(days=3):
        last = max(r.read_on for r in readings)
        out.append(Todo("meter", f"Citirea contorului (ultima: {last:%d.%m.%Y})"))

    # producția: zile lipsă de curând
    if production_days:
        start = max(min(production_days), today - timedelta(days=LOOK_BACK_DAYS))
        n = sum(start + timedelta(days=i) not in production_days for i in range((today - start).days))
        if n:
            out.append(Todo("production", f"Producția: lipsesc {days_text(n)}" if n > 1 else
                            "Producția: lipsește 1 zi"))
    return out


def todo_from_repo(repo, today: date | None = None) -> list[Todo]:
    today = today or date.today()
    first = repo.first_production_day()
    days = set(repo.production_between(first, today)) if first else set()
    return todo(repo.invoices(), repo.readings(), days, today)
