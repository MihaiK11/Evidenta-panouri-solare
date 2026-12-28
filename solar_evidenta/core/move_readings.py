"""Citirile din Excel trecute la „Producție totală (aplicație)” care sunt, de fapt, ale contorului (2.8.0).

Aplicația doar propune; alege omul, dintr-o listă.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..models import Invoice, MeterReading

MOVED_NOTE = "(mutată la 2.8.0)"


@dataclass
class Candidate:
    reading: MeterReading
    grew: float | None         # față de citirea dinainte
    produced: float | None     # cât au produs panourile între cele două citiri
    act_kwh: float | None      # vândut pe actul lunii, dacă citirile sunt la capete de lună
    suggested: bool
    why: str


def candidates(wrong: list[MeterReading], export: list[MeterReading], production: dict[date, float],
               invoices: list[Invoice]) -> list[Candidate]:
    acts = {i.month: i.injected_total_kwh for i in invoices}
    taken = {r.read_on for r in export}
    out, prev = [], None
    for r in sorted(wrong, key=lambda x: x.read_on):
        grew = made = act = None
        if prev:
            grew = r.value - prev.value
            days = [v for d, v in production.items() if prev.read_on <= d < r.read_on]
            made = sum(days) if days else None
            if prev.read_on.day == 1 and r.read_on.day == 1 and 27 < (r.read_on - prev.read_on).days < 32:
                act = acts.get(f"{prev.read_on:%Y-%m}")
        later = next((e for e in sorted(export, key=lambda x: x.read_on) if e.read_on > r.read_on), None)
        prev = r
        if r.read_on in taken:
            continue
        if later and r.value > later.value:
            ok, why = False, f"mai mare decât contorul din {later.read_on:%d.%m.%Y}"
        elif grew is None or made is None:
            ok, why = False, "nu are cu ce se compara"
        elif abs(grew - made) <= 1:
            ok, why = False, "a crescut exact cât producția: pare calculată, nu citită"
        elif grew > made:
            ok, why = False, "a crescut mai mult decât s-a produs"
        else:
            ok, why = True, "a crescut mai puțin decât s-a produs, ca un contor de rețea"
        out.append(Candidate(r, grew, made, act, ok, why))
    return out


