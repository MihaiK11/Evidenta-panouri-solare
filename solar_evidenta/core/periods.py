"""Perioade alese liber: lunile dintre două date și gruparea lor pe luni / trimestre / ani."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..config import MONTHS_RO
from ..models import MonthSummary

ROMAN = ["I", "II", "III", "IV"]


def month_range(start: str, end: str) -> list[str]:
    out, (y, m) = [], (int(start[:4]), int(start[5:7]))
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}-{m:02d}")
        y, m = y + m // 12, m % 12 + 1
    return out


def shift(month: str, n: int) -> str:
    i = int(month[:4]) * 12 + int(month[5:7]) - 1 + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


@dataclass
class Group:
    label: str
    short: str
    rows: list[MonthSummary] = field(default_factory=list)

    def total(self, attr: str) -> float | None:
        """Suma pe grup; None dacă nicio lună nu are cifra."""
        values = [getattr(s, attr) for s in self.rows if getattr(s, attr) is not None]
        return sum(values) if values else None

    @property
    def compensation_lei(self) -> float:
        return sum(s.invoice.compensation_lei or 0 for s in self.rows if s.invoice)

    def price(self, lei: str, kwh: str) -> float | None:
        """Preț mediu, doar din lunile care au și lei, și kWh."""
        both = [(getattr(s, lei), getattr(s, kwh)) for s in self.rows
                if getattr(s, lei) is not None and getattr(s, kwh)]
        total = sum(k for _l, k in both)
        return sum(v for v, _k in both) / total if total else None


def group(rows: list[MonthSummary], by: str) -> list[Group]:
    """by: month | quarter | year. Lunile rămân în ordine."""
    out: dict[str, Group] = {}
    for s in rows:
        y, m = s.month[:4], int(s.month[5:7])
        if by == "year":
            key, label, short = y, y, y
        elif by == "quarter":
            q = (m - 1) // 3
            key, label, short = f"{y}-{q}", f"Trim. {ROMAN[q]} {y}", f"{ROMAN[q]} {y}"
        else:
            key, label, short = s.month, f"{MONTHS_RO[m - 1]} {y}", f"{MONTHS_RO[m - 1][:3]} {y[2:]}"
        out.setdefault(key, Group(label, short)).rows.append(s)
    return list(out.values())
