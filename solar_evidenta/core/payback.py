"""Amortizarea panourilor: cât s-a recuperat din investiție și când se acoperă.

Două moduri de calcul:
* „benefit” — cât aduc panourile: primit pe energia vândută (+ compensații)
  + economisit (energia folosită direct de casă × preț). Plata pe curentul luat
  din rețea NU se scade: ar fi existat și fără panouri.
* „cash”    — venit − cheltuit: primit (+ compensații) − plătit la factură.
  Doar banii care intră și ies din buzunar, fără economie. Luna poate ieși pe minus.

Metoda: amortizare simplă, cumulată (investiția netă față de câștigul adunat). Pentru viitor:
* ritmul = media ultimelor 12 luni cu date (un an întreg prinde și vara, și iarna);
* panourile pierd DEGRADATION pe an (mediana din studiul NREL, Jordan & Kurtz: 0,5%/an);
* varianta prudentă: energia vândută se plătește mai prost (PRUDENT_SALE). Legea 251/2026 leagă
  prețul de bursa din România; după analiza ANRE, în 2025 prosumatorii ar fi primit 51,3 mil. lei
  în loc de 96,1 mil. lei, adică cam 53%.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..models import MonthSummary


MODES = ("benefit", "cash")
DEGRADATION = 0.005
PRUDENT_SALE = 0.53
MAX_YEARS = 60


@dataclass
class Payback:
    invested: float                          # investiția netă (minus subvenții)
    start_month: str
    recovered: float = 0.0                   # câștig adunat de la pornire
    months_with_data: int = 0
    months_without_data: list[str] = field(default_factory=list)
    avg_month: float | None = None           # ritm mediu pe lună (ultimele 12 luni cu date)
    avg_basis: int = 0                       # pe câte luni e făcută media
    last_month: str | None = None            # ultima lună cu date
    months_left: int | None = None
    payback_month: str | None = None         # luna estimată în care se acoperă investiția
    done_month: str | None = None            # luna în care s-a acoperit deja (dacă e cazul)
    prudent_months: int | None = None        # la fel, dacă energia vândută se plătește PRUDENT_SALE
    prudent_month: str | None = None
    projection: list[tuple[str, float]] = field(default_factory=list)      # suma adunată, pe viitor
    cumulative: list[tuple[str, float]] = field(default_factory=list)
    per_year: dict[int, float] = field(default_factory=dict)

    @property
    def remaining(self) -> float:
        return max(self.invested - self.recovered, 0.0)

    @property
    def percent(self) -> float:
        if self.invested <= 0:
            return 0.0
        return max(0.0, min(self.recovered / self.invested * 100, 100.0))


def month_benefit(s: MonthSummary, mode: str = "benefit") -> float | None:
    if mode == "cash":
        return s.cash_net_lei
    return s.benefit_lei


def project(remaining: float, producing: float, fixed: float = 0.0) -> list[float]:
    """Câștigul pe fiecare lună viitoare până se acoperă `remaining` (gol = nu se acoperă).

    producing = partea care vine din producție (scade cu DEGRADATION pe an); fixed = restul,
    de ex. factura plătită, cu minus.
    """
    out, left = [], remaining
    while left > 0:
        gain = producing * (1 - DEGRADATION) ** (len(out) / 12) + fixed
        if gain <= 0 or len(out) >= MAX_YEARS * 12:
            return []
        out.append(gain)
        left -= gain
    return out


def add_months(month: str, n: int) -> str:
    y, m = int(month[:4]), int(month[5:7]) - 1 + n
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def payback(summaries: list[MonthSummary], invested: float, start_month: str,
            mode: str = "benefit") -> Payback:
    """summaries: lunile de la pornire până azi, în ordine (cele fără date pot lipsi)."""
    p = Payback(invested=invested, start_month=start_month)
    by_month = {s.month: s for s in summaries if s.month >= start_month}
    if not by_month:
        return p
    benefits = {m: month_benefit(s, mode) for m, s in by_month.items()}
    with_data = sorted(m for m, v in benefits.items() if v is not None)
    if not with_data:
        return p
    p.last_month = with_data[-1]
    cum, m = 0.0, start_month
    while m <= p.last_month:
        v = benefits.get(m)
        if v is None:
            p.months_without_data.append(m)
        else:
            cum += v
            p.months_with_data += 1
            p.per_year[int(m[:4])] = p.per_year.get(int(m[:4]), 0.0) + v
        if p.done_month is None and invested > 0 and cum >= invested:
            p.done_month = m
        p.cumulative.append((m, round(cum, 2)))
        m = add_months(m, 1)
    p.recovered = round(cum, 2)
    if p.remaining > 0:
        p.done_month = None      # s-a atins, dar lunile pe minus au tras suma înapoi sub investiție

    last12 = [benefits[m] for m in with_data[-12:]]
    p.avg_basis = len(last12)
    p.avg_month = sum(last12) / len(last12)
    if p.remaining <= 0:
        p.months_left = 0
        p.payback_month = p.done_month
    else:
        months = [by_month[m] for m in with_data[-12:]]
        income = sum(s.income_lei or 0 for s in months) / len(months)
        rest = p.avg_month - income              # economisit sau, în modul „cash”, − plătit
        producing, fixed = (income, rest) if mode == "cash" else (income + rest, 0.0)
        ahead = project(p.remaining, producing, fixed)
        if ahead:
            p.months_left = len(ahead)
            p.payback_month = add_months(p.last_month, p.months_left)
            total = p.recovered
            for i, gain in enumerate(ahead, start=1):
                total += gain
                p.projection.append((add_months(p.last_month, i), total))
        prudent = project(p.remaining, producing - income * (1 - PRUDENT_SALE), fixed)
        if prudent:
            p.prudent_months = len(prudent)
            p.prudent_month = add_months(p.last_month, p.prudent_months)
    return p
