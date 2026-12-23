"""Export în Excel, în același spirit cu tabelul de până acum.

* export_report  — tot: „Pe ani” + câte o foaie pe an + facturi + citiri
* export_year    — un singur an (sumar lunar, grila zilnică, facturile și citirile lui)
* export_month   — o singură lună: rezultatul, factura, citirile și producția pe zile
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import MONTHS_RO
from ..core.calculations import month_bounds, months_of_year, summarize_from_repo

HEAD = PatternFill("solid", fgColor="FFF2CC")
WARN = PatternFill("solid", fgColor="FCE4E4")
THIN = Side(style="thin", color="BBBBBB")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

COLUMNS = [
    ("Luna", 12), ("Produs (kWh)", 12), ("Consum rețea (kWh)", 14), ("Preț (lei/kWh)", 11),
    ("Cost consum (lei)", 13), ("Injectat (kWh)", 12), ("Primit injectare (lei)", 15),
    ("Compensație (lei)", 13), ("Folosit direct de casă (kWh)", 16), ("Economie (lei)", 12),
    ("Consum total casă (kWh)", 16), ("Ieșim în plus (lei)", 14), ("Sold (lei)", 12),
    ("Verificări", 60),
]


def export_report(repo, path: Path | str, years: list[int] | None = None) -> Path:
    """Export total (sau pe anii dați)."""
    years = years or repo.years_with_data() or [date.today().year]
    wb = Workbook()
    wb.remove(wb.active)
    if len(years) > 1:
        _years_overview(wb.create_sheet("Pe ani"), repo, years)
    for year in years:
        ws = wb.create_sheet(str(year))
        _summary(ws, repo, year)
        _daily_grid(ws, repo, year, start_row=17)
    months = {f"{y:04d}" for y in years}
    _invoices_sheet(wb.create_sheet("Facturi"), repo, lambda m: m[:4] in months)
    _readings_sheet(wb.create_sheet("Citiri contor"), repo, lambda d: f"{d.year:04d}" in months)
    path = Path(path)
    wb.save(path)
    return path


def export_year(repo, path: Path | str, year: int) -> Path:
    return export_report(repo, path, [year])


def export_month(repo, path: Path | str, month: str) -> Path:
    """O lună: rezultatul pe scurt, factura, citirile și producția pe zile."""
    [s] = summarize_from_repo(repo, [month])
    wb = Workbook()
    ws = wb.active
    ws.title = f"{MONTHS_RO[s.month_no - 1]} {s.year}"
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 16
    ws.cell(1, 1, f"Evidența panourilor — {MONTHS_RO[s.month_no - 1].lower()} {s.year}").font = Font(bold=True, size=14)
    inv = s.invoice
    rows = [
        ("Produs de panouri (kWh)", s.produced_kwh),
        ("Folosit direct de casă (kWh)", s.self_consumed_kwh),
        ("Vândut în rețea (kWh)", s.injected_kwh),
        ("Cumpărat din rețea (kWh)", s.consumed_kwh),
        ("Consum total casă (kWh)", s.house_consumption_kwh),
        (None, None),
        ("+ Primit (lei)", s.income_lei),
        ("+ Economisit (lei)", s.self_consumed_value_lei),
        ("− Plătit (lei)", s.cost_lei),
        ("= Ieșim în plus (lei)", s.gain_lei),
        ("Bani reali: primit − plătit (lei)", s.cash_net_lei),
        ("Sold la sfârșitul lunii (lei)", s.balance_lei),
    ]
    r = 3
    for label, v in rows:
        if label:
            ws.cell(r, 1, label).border = BOX
            c = ws.cell(r, 2, round(v, 2) if isinstance(v, float) else v)
            c.border, c.number_format = BOX, "#,##0.00"
            if label.startswith("="):
                ws.cell(r, 1).font = c.font = Font(bold=True)
        r += 1
    if s.checks:
        r += 1
        ws.cell(r, 1, "De verificat").font = Font(bold=True)
        for chk in s.checks:
            r += 1
            ws.cell(r, 1, chk).fill = WARN
    # factura
    r += 2
    ws.cell(r, 1, "Factura").font = Font(bold=True)
    r += 1
    if inv:
        _head(ws, r, ["Rând / perioadă", "Index început", "Index sfârșit", "Tarif (lei/kWh)", "kWh", "Sumă (lei)"])
        lines = inv.lines or [None]
        for i, ln in enumerate(lines, start=1):
            r += 1
            vals = ([ln.period or f"Rândul {i}", ln.index_start, ln.index_end, ln.price, ln.kwh, ln.cost]
                    if ln else ["Total", inv.index_start, inv.index_end, inv.buy_price, inv.consumed_kwh,
                                inv.cost_lei])
            _row(ws, r, vals)
        r += 2
        _head(ws, r, ["Act de achiziție", "kWh vânduți", "Preț unitar", "Valoare (lei)"])
        r += 1
        _row(ws, r, ["Energia vândută", inv.injected_kwh, inv.sell_price, inv.injected_lei_effective])
        if inv.note:
            r += 1
            ws.cell(r, 1, f"Notă: {inv.note}")
    else:
        ws.cell(r, 1, "Nu e introdusă factura pentru luna asta.")
    # citiri
    first, last = month_bounds(month)
    r += 2
    ws.cell(r, 1, "Citiri (de la 1 ale lunii până la 1 ale lunii următoare)").font = Font(bold=True)
    r += 1
    _head(ws, r, ["Ce", "Data", "Valoare", "Notă"])
    names = {reg.id: reg.name for reg in repo.registers()}
    for rd in repo.readings():
        if first - timedelta(days=3) <= rd.read_on <= last + timedelta(days=4):
            r += 1
            _row(ws, r, [names.get(rd.register_id, "?"), rd.read_on, rd.value, rd.note or ""])
            ws.cell(r, 2).number_format = "dd.mm.yyyy"
    # producția pe zile
    r += 2
    ws.cell(r, 1, "Producția pe zile").font = Font(bold=True)
    r += 1
    _head(ws, r, ["Ziua", "kWh", "Sursa"])
    data = repo.production_between(first, last)
    for i in range(last.day):
        d = first + timedelta(days=i)
        r += 1
        v = data.get(d)
        _row(ws, r, [d, v[0] if v else None, v[1] if v else "lipsă"])
        ws.cell(r, 1).number_format = "dd.mm.yyyy (ddd)"
    r += 1
    ws.cell(r, 1, "Total").font = Font(bold=True)
    ws.cell(r, 2, f"=SUM(B{r - last.day}:B{r - 1})").font = Font(bold=True)
    path = Path(path)
    wb.save(path)
    return path


def _head(ws, r: int, titles: list[str]) -> None:
    for c, t in enumerate(titles, start=1):
        cell = ws.cell(r, c, t)
        cell.font, cell.fill, cell.border = Font(bold=True), HEAD, BOX


def _row(ws, r: int, values: list) -> None:
    for c, v in enumerate(values, start=1):
        cell = ws.cell(r, c, round(v, 3) if isinstance(v, float) else v)
        cell.border = BOX
        if isinstance(v, (int, float)) and c > 1:
            cell.number_format = "#,##0.00"


def _years_overview(ws, repo, years: list[int]) -> None:
    titles = ["An", "Produs (kWh)", "Folosit direct de casă (kWh)", "Vândut (kWh)", "Cumpărat (kWh)",
              "Primit (lei)", "Economisit (lei)", "Plătit (lei)", "Ieșim în plus (lei)", "Sold la final (lei)"]
    _head(ws, 1, titles)
    for c, w in enumerate([8, 13, 16, 13, 13, 13, 14, 13, 15, 15], start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.row_dimensions[1].height = 32
    for c in range(1, len(titles) + 1):
        ws.cell(1, c).alignment = Alignment(wrap_text=True, vertical="center")
    for r, year in enumerate(years, start=2):
        ss = summarize_from_repo(repo, months_of_year(year))

        def tot(attr):
            vals = [getattr(x, attr) for x in ss if getattr(x, attr) is not None]
            return round(sum(vals), 2) if vals else None
        balance = next((x.balance_lei for x in reversed(ss) if x.balance_lei is not None), None)
        _row(ws, r, [year, tot("produced_kwh"), tot("self_consumed_kwh"), tot("injected_kwh"),
                     tot("consumed_kwh"), tot("income_lei"), tot("self_consumed_value_lei"), tot("cost_lei"),
                     tot("gain_lei"), balance])
        ws.cell(r, 1).number_format = "0"
    r = len(years) + 2
    ws.cell(r, 1, "Total").font = Font(bold=True)
    for c in range(2, 10):
        col = get_column_letter(c)
        cell = ws.cell(r, c, f"=SUM({col}2:{col}{r - 1})")
        cell.font, cell.number_format = Font(bold=True), "#,##0.00"


def _invoices_sheet(ws, repo, keep) -> None:
    _head(ws, 1, ["Luna", "Perioadă", "Index început", "Index sfârșit", "Tarif (lei/kWh)", "kWh", "Sumă (lei)",
                  "kWh vânduți", "Preț vânzare", "Primit (lei)", "Notă"])
    for c, w in enumerate([12, 18, 13, 13, 13, 10, 12, 12, 12, 12, 30], start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    r = 1
    for inv in repo.invoices():
        if not keep(inv.month):
            continue
        label = f"{MONTHS_RO[int(inv.month[5:7]) - 1]} {inv.month[:4]}"
        lines = inv.lines or [None]
        for i, ln in enumerate(lines):
            r += 1
            base = ([ln.period or "", ln.index_start, ln.index_end, ln.price, ln.kwh, ln.cost] if ln else
                    ["", inv.index_start, inv.index_end, inv.buy_price, inv.consumed_kwh, inv.cost_lei])
            sold = ([inv.injected_kwh, inv.sell_price, inv.injected_lei_effective, inv.note or ""] if i == 0
                    else [None, None, None, ""])
            _row(ws, r, [label if i == 0 else ""] + base + sold)


def _readings_sheet(ws, repo, keep) -> None:
    _head(ws, 1, ["Data", "Ce", "Valoare", "Notă"])
    for c, w in enumerate([12, 36, 14, 30], start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    names = {reg.id: reg.name for reg in repo.registers()}
    r = 1
    for rd in repo.readings():
        if keep(rd.read_on):
            r += 1
            _row(ws, r, [rd.read_on, names.get(rd.register_id, "?"), rd.value, rd.note or ""])
            ws.cell(r, 1).number_format = "dd.mm.yyyy"


def _summary(ws, repo, year: int) -> None:
    for c, (title, width) in enumerate(COLUMNS, start=1):
        cell = ws.cell(1, c, title)
        cell.font, cell.fill, cell.border = Font(bold=True), HEAD, BOX
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.row_dimensions[1].height = 32
    for i, s in enumerate(summarize_from_repo(repo, months_of_year(year)), start=2):
        inv = s.invoice
        values = [
            MONTHS_RO[s.month_no - 1], s.produced_kwh, s.consumed_kwh,
            inv.buy_price if inv else None, s.cost_lei, s.injected_kwh, s.injected_lei,
            inv.compensation_lei if inv else None, s.self_consumed_kwh, s.self_consumed_value_lei,
            s.house_consumption_kwh, s.gain_lei, s.balance_lei, "; ".join(s.checks),
        ]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(i, c, round(v, 2) if isinstance(v, float) else v)
            cell.border = BOX
            if c > 1 and c < len(values):
                cell.number_format = "#,##0.00"
            if s.checks and c == len(values):
                cell.fill = WARN
    total_row = 14
    ws.cell(total_row, 1, "Total").font = Font(bold=True)
    for c in (2, 3, 5, 6, 7, 8, 9, 10, 11, 12):
        col = get_column_letter(c)
        cell = ws.cell(total_row, c, f"=SUM({col}2:{col}13)")
        cell.font, cell.number_format = Font(bold=True), "#,##0.00"


def _daily_grid(ws, repo, year: int, start_row: int) -> None:
    ws.cell(start_row - 1, 1, "Producție zilnică (kWh)").font = Font(bold=True)
    ws.cell(start_row, 1, "Luna").font = Font(bold=True)
    for d in range(1, 32):
        cell = ws.cell(start_row, d + 1, d)
        cell.font, cell.fill = Font(bold=True), HEAD
    ws.cell(start_row, 33, "Total").font = Font(bold=True)
    data = repo.production_between(date(year, 1, 1), date(year, 12, 31))
    for m in range(1, 13):
        r = start_row + m
        ws.cell(r, 1, MONTHS_RO[m - 1])
        for d in range(1, calendar.monthrange(year, m)[1] + 1):
            v = data.get(date(year, m, d))
            if v:
                ws.cell(r, d + 1, v[0])
        ws.cell(r, 33, f"=SUM(B{r}:AF{r})").font = Font(bold=True)
