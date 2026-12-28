"""Zilele fără lumină: panourile n-au produs nimic sau aproape nimic.

* „zero”    — 0 kWh (din Solarman, scris de mână sau marcat „fără lumină”)
* „low”     — foarte puțin, sub pragul ales (implicit 1 kWh)
* „missing” — zi trecută fără nicio valoare: nu știm dacă n-a fost lumină sau lipsesc datele
Ziua de azi nu se judecă: nu s-a terminat.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

DEFAULT_THRESHOLD = 1.0


@dataclass
class DarkDay:
    day: date
    kwh: float | None
    source: str | None
    kind: str           # zero | low | missing


def classify(day: date, kwh: float | None, threshold: float, today: date | None = None) -> str | None:
    if day >= (today or date.today()):
        return None
    if kwh is None:
        return "missing"
    if kwh <= 0:
        return "zero"
    return "low" if kwh < threshold else None


def dark_days(data: dict[date, tuple[float, str]], start: date, end: date, threshold: float,
              today: date | None = None) -> list[DarkDay]:
    out, d = [], start
    while d <= end:
        kwh, source = data.get(d, (None, None))
        kind = classify(d, kwh, threshold, today)
        if kind:
            out.append(DarkDay(d, kwh, source, kind))
        d += timedelta(days=1)
    return out
