"""Cât a trecut prin contor într-o lună, chiar dacă nu a fost citit exact pe 1.

Între două citiri se știe exact cât s-a strâns. Dacă un capăt de lună cade între ele, energia se
împarte pe zile: cea dată în rețea după producția fiecărei zile, cea cumpărată în mod egal.
Totalul dintre citiri rămâne exact; doar împărțirea pe luni e o estimare.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..models import MeterReading

NEAR_DAYS = 3          # o citire la câteva zile de 1 ale lunii ține loc de citirea de pe 1
MAX_GAP_DAYS = 100     # peste atât, împărțirea pe luni ar fi ghicit


@dataclass
class MeterMonth:
    kwh: float
    estimated: bool            # un capăt de lună e calculat între două citiri
    until: date | None = None  # luna nu e închisă: citirea ultimă e din ziua asta


def _weights(a: date, b: date, production: dict[date, float] | None) -> list[float]:
    days = [a + timedelta(days=i) for i in range((b - a).days)]
    known = [production[d] for d in days if d in production] if production else []
    if not known or sum(known) <= 0:
        return [1.0] * len(days)
    mean = sum(known) / len(known)
    return [production.get(d, mean) for d in days]


def value_at(readings: list[MeterReading], day: date,
             production: dict[date, float] | None = None) -> tuple[float, bool] | None:
    """(indexul în dimineața zilei, estimat?) sau None. `readings` în ordinea datei."""
    if not readings:
        return None
    near = min(readings, key=lambda r: abs((r.read_on - day).days))
    if abs((near.read_on - day).days) <= NEAR_DAYS:
        return near.value, False
    before = [r for r in readings if r.read_on < day]
    after = [r for r in readings if r.read_on > day]
    if not before or not after:
        return None
    a, b = before[-1], after[0]
    if (b.read_on - a.read_on).days > MAX_GAP_DAYS or b.value < a.value:
        return None
    w = _weights(a.read_on, b.read_on, production)
    return a.value + (b.value - a.value) * sum(w[:(day - a.read_on).days]) / sum(w), True


def meter_month(readings: list[MeterReading], first: date, next_first: date,
                production: dict[date, float] | None = None) -> MeterMonth | None:
    readings = sorted(readings, key=lambda r: r.read_on)
    start = value_at(readings, first, production)
    if start is None:
        return None
    end = value_at(readings, next_first, production)
    if end is not None:
        return MeterMonth(end[0] - start[0], start[1] or end[1]) if end[0] >= start[0] else None
    inside = [r for r in readings if first + timedelta(days=NEAR_DAYS) < r.read_on < next_first]
    if inside and inside[-1].value >= start[0]:
        return MeterMonth(inside[-1].value - start[0], start[1], inside[-1].read_on)
    return None
