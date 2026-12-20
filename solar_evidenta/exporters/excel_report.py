"""Export în Excel, în același spirit cu tabelul de până acum:
o foaie pe an cu sumarul lunar + grila zilnică a producției."""
from __future__ import annotations

import calendar
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import MONTHS_RO
from ..core.calculations import months_of_year, summarize_from_repo

HEAD = PatternFill("solid", fgColor="FFF2CC")
WARN = PatternFill("solid", fgColor="FCE4E4")
THIN = Side(style="thin", color="BBBBBB")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

COLUMNS = [
    ("Luna", 12), ("Produs (kWh)", 12), ("Consum rețea (kWh)", 14), ("Preț (lei/kWh)", 11),
    ("Cost consum (lei)", 13), ("Injectat (kWh)", 12), ("Primit injectare (lei)", 15),
    ("Compensație (lei)", 13), ("Consumat din panouri (kWh)", 16), ("Economie (lei)", 12),
    ("Consum total casă (kWh)", 16), ("Ieșim în plus (lei)", 14), ("Sold (lei)", 12),
    ("Verificări", 60),
]


def export_report(repo, path: Path | str, years: list[int] | None = None) -> Path:
    years = years or repo.years_with_data() or [date.today().year]
    wb = Workbook()
    wb.remove(wb.active)
    for year in years:
        ws = wb.create_sheet(str(year))
        _summary(ws, repo, year)
        _daily_grid(ws, repo, year, start_row=17)
    path = Path(path)
    wb.save(path)
    return path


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
