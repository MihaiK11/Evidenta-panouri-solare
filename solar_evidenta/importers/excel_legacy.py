"""Import din Excel-ul ținut până acum (o foaie pe an: „2024”, „2025”, …).

Ce se importă:
  * grila „Lunile anului × zilele 1–31” -> producția zilnică
  * blocul lunar (rândul cu numele lunii în coloana A) -> facturi:
      index început/sfârșit („Date factura”), preț cumpărare (= lei / kWh),
      kWh și lei achitați de furnizor, reținut, compensație
  * „Date energie produsă aplicație” (înc./sf. lunii) -> citiri ale contorului
    de producție din aplicație (folosite când lipsesc zilele)
  * soldul reportat („Date din <an>”) al celei mai recente foi -> sold inițial

Coloanele se găsesc după titlurile din antet, nu după litere, pentru că
s-au mutat de la un an la altul. Citirile „Date contor” nu se importă (au fost
folosite diferit de la lună la lună) — de acum se introduc în tab-ul Contor.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import openpyxl

from ..config import MONTHS_RO
from ..models import Invoice, MeterReading


def _norm(text) -> str:
    if text is None:
        return ""
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


_MONTHS = {_norm(m): i for i, m in enumerate(MONTHS_RO, start=1)}


def _num(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        found = re.findall(r"-?\d+(?:[.,]\d+)?", value)
        if found:
            return float(found[-1].replace(",", "."))
    return None


@dataclass
class ImportReport:
    production_days: int = 0
    app_counter_readings: int = 0
    invoices: int = 0
    opening_balance: float | None = None
    opening_month: str | None = None
    warnings: list[str] = field(default_factory=list)
    years: list[int] = field(default_factory=list)

    def text(self) -> str:
        lines = [
            f"Ani găsiți: {', '.join(map(str, self.years)) or '—'}",
            f"Zile de producție importate: {self.production_days}",
            f"Facturi (luni) importate: {self.invoices}",
            f"Citiri contor producție (aplicație): {self.app_counter_readings}",
        ]
        if self.opening_balance is not None:
            lines.append(f"Sold inițial: {self.opening_balance:.2f} lei de la {self.opening_month}")
        if self.warnings:
            lines.append("")
            lines.append("Atenție:")
            lines += [f"  • {w}" for w in self.warnings]
        return "\n".join(lines)


@dataclass
class ParsedSheet:
    year: int
    production: list[tuple[date, float]] = field(default_factory=list)
    invoices: list[Invoice] = field(default_factory=list)
    app_counter: list[tuple[date, float]] = field(default_factory=list)
    carried_balance: float | None = None
    warnings: list[str] = field(default_factory=list)


def parse_workbook(path: Path | str) -> list[ParsedSheet]:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    sheets = []
    for ws in wb.worksheets:
        title = ws.title.strip()
        if not title.isdigit():
            continue
        sheets.append(_parse_sheet(ws, int(title)))
    return sheets


def _parse_sheet(ws, year: int) -> ParsedSheet:
    out = ParsedSheet(year=year)
    cells = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}

    # --- sold reportat: „Date din 2025” + o valoare numerică pe rândul următor
    for (r, c), v in cells.items():
        if _norm(v).startswith("date din"):
            nums = [val for (rr, cc), val in cells.items() if rr == r + 1 and _num(val) is not None
                    and not isinstance(val, str)]
            if nums:
                out.carried_balance = float(nums[0])
            break

    # --- grila zilnică
    grid = next(((r, c) for (r, c), v in cells.items() if _norm(v) == "lunile anului"), None)
    if grid:
        hr, mc = grid
        day_cols = {c: int(v) for (r, c), v in cells.items()
                    if r == hr and isinstance(v, (int, float)) and float(v).is_integer() and 1 <= v <= 31}
        for r in range(hr + 1, hr + 14):
            month = _MONTHS.get(_norm(cells.get((r, mc))))
            if not month:
                continue
            row_days = 0
            for c, day in day_cols.items():
                val = _num(cells.get((r, c))) if not isinstance(cells.get((r, c)), str) else None
                if val is None:
                    continue
                try:
                    d = date(year, month, day)
                except ValueError:
                    continue
                out.production.append((d, val))
                row_days += 1
            if row_days == 0:
                # e.g. doar un total lunar scris de mână
                totals = [v for (rr, cc), v in cells.items() if rr == r and cc > max(day_cols or [0])
                          and isinstance(v, (int, float)) and v > 0]
                if totals:
                    out.warnings.append(
                        f"{year}: {MONTHS_RO[month - 1]} are doar total lunar ({totals[0]:g} kWh), fără zile"
                    )
    else:
        out.warnings.append(f"{year}: nu am găsit grila „Lunile anului”")

    # --- blocul lunar
    head = next(((r, c) for (r, c), v in cells.items() if _norm(v).startswith("luna tarif")), None)
    if not head:
        out.warnings.append(f"{year}: nu am găsit antetul „Luna tarif”")
        return out
    top_row = head[0]
    sub_row = top_row + 1
    top = {c: _norm(v) for (r, c), v in cells.items() if r == top_row}
    sub = {c: _norm(v) for (r, c), v in cells.items() if r == sub_row}

    def col_top(prefix: str) -> int | None:
        return next((c for c, v in sorted(top.items()) if v.startswith(prefix)), None)

    def col_sub(*needles: str) -> int | None:
        return next((c for c, v in sorted(sub.items()) if all(n in v for n in needles)), None)

    inv_start = col_top("date factura")
    app_start = col_top("date energie")
    cols = {
        "consumed": col_sub("consumat (kw)"),
        "cost": col_sub("consumat", "achitat", "lei"),
        "inj_kwh": col_sub("achitat fee", "(kw)"),
        "inj_lei": col_sub("achitat fee", "(lei)"),
        "ret_kwh": col_sub("retinut", "(kw)"),
        "ret_lei": col_sub("retinut", "(lei)"),
        "comp": col_sub("compensatie"),
    }

    def val(r: int, key: str, allow_next_row: bool = True) -> float | None:
        c = cols.get(key)
        if c is None:
            return None
        v = cells.get((r, c))
        if v is None and allow_next_row:
            v = cells.get((r + 1, c))
        return None if isinstance(v, str) else _num(v)

    for r in range(sub_row + 1, sub_row + 30):
        month = _MONTHS.get(_norm(cells.get((r, 1))))
        if not month:
            continue
        if app_start:
            a0, a1 = _num(cells.get((r, app_start))), _num(cells.get((r, app_start + 1)))
            first = date(year, month, 1)
            nxt = date(year + (month == 12), month % 12 + 1, 1)
            if a0 is not None and a1 is not None and a1 >= a0:
                out.app_counter += [(first, a0), (nxt, a1)]
        inv = Invoice(month=f"{year:04d}-{month:02d}")
        if inv_start:
            inv.index_start = _num(cells.get((r, inv_start)))
            inv.index_end = _num(cells.get((r, inv_start + 1)))
        consumed, cost = val(r, "consumed", False), val(r, "cost", False)
        if consumed and cost and consumed > 0:
            inv.buy_price = round(cost / consumed, 4)
        inv.injected_kwh = val(r, "inj_kwh", False)
        inv.injected_lei = val(r, "inj_lei")
        inv.retained_kwh = val(r, "ret_kwh")
        inv.retained_lei = val(r, "ret_lei")
        inv.compensation_lei = val(r, "comp")
        inv.sell_price = _num(cells.get((r + 1, 1)))
        if inv.sell_price is None and inv.injected_kwh and inv.injected_lei:
            inv.sell_price = round(inv.injected_lei / inv.injected_kwh, 4)
        if isinstance(cells.get((r + 1, 1)), str):
            inv.note = f"Din Excel: {cells.get((r + 1, 1)).strip()}"

        has_data = any(x not in (None, 0) for x in (
            inv.index_end, inv.injected_kwh, inv.injected_lei, inv.compensation_lei))
        if has_data:
            out.invoices.append(inv)
    return out


def import_workbook(repo, path: Path | str, set_opening_balance: bool = True) -> ImportReport:
    report = ImportReport()
    sheets = parse_workbook(path)
    for sh in sorted(sheets, key=lambda s: s.year):
        report.years.append(sh.year)
        report.production_days += repo.upsert_production_many(sh.production, source="excel")
        reg = repo.register_by_code("production")
        if reg:
            for d, value in sh.app_counter:
                repo.save_reading(MeterReading(reg.id, d, value, "din Excel"))
            report.app_counter_readings += len(sh.app_counter)
        for inv in sh.invoices:
            repo.save_invoice(inv)
            report.invoices += 1
        report.warnings += sh.warnings

    if set_opening_balance:
        with_balance = [s for s in sheets if s.carried_balance is not None]
        if with_balance:
            latest = max(with_balance, key=lambda s: s.year)
            report.opening_balance = latest.carried_balance
            report.opening_month = f"{latest.year:04d}-01"
            repo.set_setting("opening_balance", f"{latest.carried_balance:.2f}")
            repo.set_setting("opening_month", report.opening_month)
    return report
