"""Calculele lunare — aceeași logică ca în Excel-ul folosit până acum.

Pe lună:
  consum din rețea (kWh)   = index sfârșit − index început (de pe factură;
                             dacă nu e factură, diferența de la contor)
  cost consum (lei)        = consum × preț cumpărare
  produs (kWh)             = suma zilelor din aplicația Solarman
  injectat (kWh)           = achitat + reținut de furnizor (sau contor 2.8.0)
  consumat din panouri     = produs − injectat
  valoare din panouri (lei)= consumat din panouri × preț cumpărare
  consum total casă        = din rețea + din panouri
  sold (lei)               = sold luna trecută + lei primiți pentru injectare
                             + compensație + ajustări − cost consum

  IEȘIM ÎN PLUS (lei)      = primit de la furnizor (+ compensație)
                             + economie din consumul propriu
                             − plătit pentru consumul din rețea
  bani reali (lei)         = primit (+ compensație) − plătit
                             (fără economie: doar ce intră și iese din buzunar)

Modulul nu știe nimic de interfață sau de baza de date: primește date, întoarce
rezultate, deci se poate testa ușor (vezi tests/test_calculations.py).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from ..models import Invoice, MeterReading, MeterRegister, MonthSummary
from .format import days_text, fmt, fmt_exact, month_label
from .meter_month import meter_month, MeterMonth
from .periods import month_range


@dataclass
class Tolerance:
    kwh: float = 2.0       # diferență absolută acceptată
    percent: float = 2.0   # sau procentuală, oricare e mai mare
    lei: float = 0.05

    def exceeded(self, a: float, b: float) -> bool:
        diff = abs(a - b)
        return diff > max(self.kwh, abs(b) * self.percent / 100)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_bounds(month: str) -> tuple[date, date]:
    y, m = int(month[:4]), int(month[5:7])
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def months_of_year(year: int) -> list[str]:
    return [f"{year:04d}-{m:02d}" for m in range(1, 13)]


def previous_month(month: str) -> str:
    first, _ = month_bounds(month)
    return month_key(first - timedelta(days=1))


def meter_delta(readings: list[MeterReading], month: str) -> float | None:
    """Câți kWh a numărat contorul într-o lună.

    Început = ultima citire până la 1 ale lunii inclusiv.
    Sfârșit = ultima citire până la 1 ale lunii următoare inclusiv
    (citirea făcută pe 1 a lunii următoare închide luna curentă).
    """
    first, last = month_bounds(month)
    next_first = last + timedelta(days=1)
    ordered = sorted(readings, key=lambda r: r.read_on)
    start = next((r for r in reversed(ordered) if r.read_on <= first), None)
    end = next((r for r in reversed(ordered) if r.read_on <= next_first), None)
    if start is None or end is None or end.read_on <= start.read_on:
        return None
    return end.value - start.value


def summarize(
    months: list[str],
    production: dict[date, float],
    registers: list[MeterRegister],
    readings: list[MeterReading],
    invoices: list[Invoice],
    opening_balance: float = 0.0,
    opening_month: str | None = None,
    tolerance: Tolerance | None = None,
    today: date | None = None,
) -> list[MonthSummary]:
    """Calculează sumarul pentru lunile cerute (în ordine cronologică)."""
    tol = tolerance or Tolerance()
    today = today or date.today()
    inv_by_month = {i.month: i for i in invoices}
    by_register: dict[int, list[MeterReading]] = {}
    for r in readings:
        by_register.setdefault(r.register_id, []).append(r)

    if not months:
        return []
    # Soldul e cumulat, deci parcurgem continuu de la cea mai veche lună relevantă
    # (luna de pornire a soldului sau prima factură) până la ultima lună cerută.
    start = min([min(months)] + ([opening_month] if opening_month else [])
                + ([min(inv_by_month)] if inv_by_month else []))
    end = max(months)
    timeline: list[str] = []
    cur = start
    while cur <= end:
        timeline.append(cur)
        y, mo = int(cur[:4]), int(cur[5:7])
        cur = f"{y + (mo == 12):04d}-{(mo % 12) + 1:02d}"

    balance = opening_balance
    last_buy_price: float | None = None
    results: dict[str, MonthSummary] = {}
    prices: dict[str, float | None] = {}
    prev_invoice: Invoice | None = None
    for month in timeline:
        first, last = month_bounds(month)
        s = MonthSummary(month=month, days_in_month=last.day)

        # contor: consumul / injectarea se adună pe tip; contoarele de producție
        # (aplicație, invertor) se țin separat — sunt două surse pentru același lucru
        by_code: dict[str, float] = {}
        exported: list[MeterMonth] = []
        for reg in registers:
            readings_of = by_register.get(reg.id, [])
            if reg.kind == "production":
                delta = meter_delta(readings_of, month)
            else:
                mm = meter_month(readings_of, first, last + timedelta(days=1),
                                 production if reg.kind == "export" else None)
                delta = mm.kwh if mm else None
                if mm and reg.kind == "export":
                    exported.append(mm)
                if mm and mm.until is None and reg.kind == "import":
                    s.meter_import_kwh = (s.meter_import_kwh or 0.0) + mm.kwh
            if delta is None:
                continue
            by_code[reg.code] = delta
            if reg.kind != "production":
                s.meter_deltas[reg.kind] = s.meter_deltas.get(reg.kind, 0.0) + delta
        app_counter, inverter = by_code.get("production"), by_code.get("inverter")
        if app_counter is not None or inverter is not None:
            s.meter_deltas["production"] = app_counter if app_counter is not None else inverter

        # producție: suma zilelor; fără zile -> contorul invertorului, apoi cel din aplicație
        days = {d: v for d, v in production.items() if first <= d <= last}
        s.production_days = len(days)
        if days:
            s.produced_kwh = round(sum(days.values()), 3)
            s.produced_source = "zile"
        elif inverter is not None:
            s.produced_kwh = inverter
            s.produced_source = "contor invertor"
        elif app_counter is not None:
            s.produced_kwh = app_counter
            s.produced_source = "contor aplicație"

        # factură
        inv = inv_by_month.get(month)
        s.invoice = inv
        if inv and inv.buy_price is not None:
            last_buy_price = inv.buy_price
        buy_price = inv.buy_price if inv and inv.buy_price is not None else last_buy_price

        s.consumed_kwh = inv.consumed_kwh if inv and inv.consumed_kwh is not None else s.meter_deltas.get("import")
        if inv and inv.cost_lei is not None:
            s.cost_lei = inv.cost_lei
        elif s.consumed_kwh is not None and buy_price is not None:
            s.cost_lei = s.consumed_kwh * buy_price

        s.injected_kwh = (inv.injected_total_kwh if inv and inv.injected_total_kwh is not None
                          else s.meter_deltas.get("export"))
        s.injected_lei = inv.injected_lei_effective if inv else None

        # folosit direct = produs − plecat fizic în rețea. Contorul (2.8.0) e sursa exactă; pe act
        # poate fi mai puțin decât s-a dat (reținut, plafonat) sau altă perioadă decât luna
        s.meter_estimated = any(m.estimated for m in exported)
        source = "contor (estimat între două citiri)" if s.meter_estimated else "contor"
        until = min((m.until for m in exported if m.until), default=None)
        if exported and until is None:
            s.meter_export_kwh = s.exported_kwh = sum(m.kwh for m in exported)
            s.exported_source = source
        else:
            s.exported_kwh = s.injected_kwh
            from_meter = exported and (inv is None or inv.injected_total_kwh is None)
            s.exported_source = source if from_meter else "factură"
        if s.produced_kwh is not None and s.exported_kwh is not None:
            made = s.produced_kwh
            if days and until and s.exported_source != "factură":      # luna în curs: doar până la citire
                made = sum(v for d, v in days.items() if d < until)
            s.self_consumed_kwh = made - s.exported_kwh      # corectat mai jos, dacă iese cu minus
        prices[month] = s.buy_price = buy_price

        # cât ieșim în plus
        comp = (inv.compensation_lei or 0) if inv else 0
        if s.injected_lei is not None or comp:
            s.income_lei = (s.injected_lei or 0) + comp
        if s.income_lei is not None or s.cost_lei is not None:
            s.cash_net_lei = (s.income_lei or 0) - (s.cost_lei or 0)

        # sold
        if opening_month and month >= opening_month:
            balance += (s.injected_lei or 0) + ((inv.compensation_lei or 0) if inv else 0) \
                + ((inv.adjustment_lei or 0) if inv else 0) - (s.cost_lei or 0)
            s.balance_lei = round(balance, 2)

        # aceeași mărime din surse diferite (aplicație / factură / contor)
        def add(key, label, value):
            if value is not None:
                s.sources.setdefault(key, {})[label] = value
        if days:
            add("produced", "Aplicație (suma zilelor)", round(sum(days.values()), 2))
        add("produced", "Aplicație (contor total)", app_counter)
        add("produced", "Invertor (Total)", inverter)
        add("consumed", "Factură", inv.consumed_kwh if inv else None)
        add("consumed", "Contor (consum)", s.meter_deltas.get("import"))
        add("injected", "Factură", inv.injected_total_kwh if inv else None)
        add("injected", "Contor (injectat)", s.meter_deltas.get("export"))
        for key, vals in s.sources.items():
            if len(vals) >= 2:
                lo, hi = min(vals.values()), max(vals.values())
                if tol.exceeded(hi, lo):
                    s.mismatches[key] = " • ".join(f"{k}: {fmt(v)} kWh" for k, v in vals.items()) \
                        + f"  (diferență {fmt(hi - lo)} kWh)"
        s_checks_extra = []
        if "produced" in s.mismatches and s.production_days == s.days_in_month:
            vals = s.sources["produced"]
            s_checks_extra = ["Producția diferă între surse: "
                              + ", ".join(f"{k.lower()} {fmt(v)} kWh" for k, v in vals.items())]

        s.checks = _checks(s, inv, prev_invoice, tol, today) + s_checks_extra
        if inv:
            prev_invoice = inv
        results[month] = s

    _fix_negative_self([results[m] for m in timeline], tol)
    for month, s in results.items():
        if s.self_consumed_kwh is not None:
            if prices[month] is not None:
                s.self_consumed_value_lei = s.self_consumed_kwh * prices[month]
            if s.consumed_kwh is not None:
                s.house_consumption_kwh = s.consumed_kwh + s.self_consumed_kwh
        if s.cash_net_lei is not None:
            s.gain_lei = s.cash_net_lei + (s.self_consumed_value_lei or 0)
    return [results[m] for m in months]


def _fix_negative_self(rows: list[MonthSummary], tol: Tolerance) -> None:
    """„Folosit direct de casă” = produs − vândut nu poate fi cu minus. Când iese așa:

    * lipsesc zile de producție -> nu se știe cât s-a folosit (None), nu inventăm o cifră;
    * producția e completă -> factura nu s-a încheiat exact la capăt de lună, deci câțiva kWh
      sunt trecuți în luna vecină: luna primește 0, iar diferența se scade din vecine
      (întâi cea dinainte). Totalul pe mai multe luni rămâne același.
    """
    for s in rows:
        s.self_raw_kwh = s.self_consumed_kwh
    for i, s in enumerate(rows):
        if s.self_consumed_kwh is None or s.self_consumed_kwh >= 0:
            continue
        sold_more = (f"S-a vândut ({fmt(s.exported_kwh, 0)} kWh) mai mult decât s-a produs "
                     f"({fmt(s.produced_kwh, 0)} kWh)")
        if s.produced_source == "zile" and s.production_days < s.days_in_month:
            s.self_consumed_kwh = None
            s.self_note = (f"{sold_more}, pentru că lipsesc datele de producție din "
                           f"{days_text(s.days_in_month - s.production_days)}. Nu se știe cât s-a folosit direct "
                           "de casă.")
            s.checks.append(s.self_note)
            continue
        left, s.self_consumed_kwh = -s.self_consumed_kwh, 0.0
        taken = []
        for j in (i - 1, i + 1, i - 2, i + 2):
            if left <= 0 or not 0 <= j < len(rows):
                continue
            near = rows[j]
            part = min(left, max(near.self_consumed_kwh or 0.0, 0.0))
            if part > 0:
                near.self_consumed_kwh -= part
                left -= part
                name = month_label(near.month).lower()
                taken.append(f"{fmt(part, 0)} kWh din {name}")
                note = f"Am scăzut {fmt(part, 0)} kWh vânduți, trecuți la {month_label(s.month).lower()}."
                near.self_note = f"{near.self_note} {note}".strip()
        s.self_note = (f"{sold_more}."
                       + (f" Diferența s-a scăzut: {', '.join(taken)}." if taken else ""))
        s.self_unsolved_kwh = left if left >= 0.5 else 0.0
        if left > max(tol.kwh, s.exported_kwh * tol.percent / 100):
            s.checks.append(f"{sold_more} — verifică kWh vânduți din act și producția")


def _checks(s: MonthSummary, inv: Invoice | None, prev: Invoice | None,
            tol: Tolerance, today: date) -> list[str]:
    """Verificările pe care le face mama manual, cu chitanța în mână."""
    out: list[str] = []
    first, last = month_bounds(s.month)
    month_over = last < today

    if month_over and s.production_days and s.production_days < s.days_in_month:
        out.append(f"Lipsesc date de producție pentru {s.days_in_month - s.production_days} zile")

    if inv:
        if inv.consumed_kwh is not None and inv.consumed_kwh < 0:
            out.append("Index sfârșit mai mic decât index început pe factură")
        meter_in = s.meter_deltas.get("import")
        if inv.consumed_kwh is not None and meter_in is not None and tol.exceeded(inv.consumed_kwh, meter_in):
            out.append(f"Consum factură {fmt(inv.consumed_kwh)} kWh ≠ contor {fmt(meter_in)} kWh")
        meter_out = s.meter_deltas.get("export")
        if inv.injected_total_kwh is not None and meter_out is not None \
                and tol.exceeded(inv.injected_total_kwh, meter_out):
            out.append(f"Injectat factură {fmt(inv.injected_total_kwh)} kWh ≠ contor {fmt(meter_out)} kWh")
        if inv.injected_lei is not None and inv.injected_kwh is not None and inv.sell_price is not None:
            expected = inv.injected_kwh * inv.sell_price
            if abs(expected - inv.injected_lei) > tol.lei:
                out.append(f"Suma pt. injectare {fmt(inv.injected_lei)} lei ≠ "
                           f"{fmt(inv.injected_kwh)} × {fmt_exact(inv.sell_price)} = {fmt(expected)} lei")
        if prev and prev.index_end is not None and inv.index_start is not None \
                and abs(prev.index_end - inv.index_start) > 0.5:
            out.append(f"Indexul de început ({fmt_exact(inv.index_start)}) nu continuă factura "
                       f"{prev.month} ({fmt_exact(prev.index_end)})")
    elif month_over and (s.produced_kwh or s.meter_deltas):
        out.append("Nu este introdusă factura")

    return out


def summarize_from_repo(repo, months: list[str], today: date | None = None,
                        invoices: list[Invoice] | None = None) -> list[MonthSummary]:
    """Adaptor: citește tot ce trebuie din Repository și apelează summarize().

    Se calculează mereu tot istoricul, apoi se întorc doar lunile cerute: o lună arată la fel
    oriunde e afișată, chiar dacă se corectează cu luna vecină. `invoices` înlocuiește facturile
    salvate (factura aflată în lucru).
    """
    if not months:
        return []
    invoices = repo.invoices() if invoices is None else invoices
    first_day, last_day = repo.first_production_day(), repo.last_production_day()
    known = [*months, *(i.month for i in invoices), *(month_key(d) for d in (first_day, last_day) if d)]
    if repo.get_setting("opening_month"):
        known.append(repo.get_setting("opening_month"))
    every = month_range(min(known), max(known))
    production = {d: v for d, (v, _src) in repo.production_between(first_day, last_day).items()} if first_day else {}
    tol = Tolerance(
        kwh=repo.get_float_setting("tolerance_kwh", 2.0),
        percent=repo.get_float_setting("tolerance_percent", 2.0),
    )
    rows = summarize(
        months=every,
        production=production,
        registers=repo.registers(),
        readings=repo.readings(),
        invoices=invoices,
        opening_balance=repo.get_float_setting("opening_balance", 0.0),
        opening_month=repo.get_setting("opening_month") or None,
        tolerance=tol,
        today=today,
    )
    by_month = {s.month: s for s in rows}
    return [by_month[m] for m in months]
