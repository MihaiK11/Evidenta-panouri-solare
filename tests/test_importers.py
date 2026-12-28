from datetime import date

import openpyxl
import pytest

from solar_evidenta.db import Repository, connect
from solar_evidenta.importers.csv_production import parse_csv
from solar_evidenta.importers.excel_legacy import import_workbook


@pytest.fixture
def repo(tmp_path):
    return Repository(connect(tmp_path / "t.db"))


def _legacy_workbook(path):
    """Reproduce pe scurt așezarea foii „2026” din Excel-ul vechi (cu valori, nu formule)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "2026"
    ws["A1"], ws["O2"] = "Date din 2025", 7804.33
    ws["A3"], ws["B3"], ws["D3"], ws["F3"] = "Luna tarif FEE-Nord", "Date energie produsă aplicație", \
        "Date contor", "Date factura"
    heads = ["înc.lunii", "sf.lunii", "înc.lunii", "sf.lunii", "înc.lunii", "sf.lunii", "consumat (kw)",
             "consumat -achitat(lei)", "produs (kw)/aplicație", "consumat de la panouri (kw/lei)",
             "Total produs panouri", "Achitat FEE-Nord (kw)", "Achitat FEE-Nord (lei)", "Sold la sfîrșit"]
    for i, h in enumerate(heads, start=2):
        ws.cell(4, i, h)
    ws["Q4"] = "Lunile anului"
    for d in range(1, 32):
        ws.cell(4, 17 + d, d)
    ws["Q5"], ws["R5"], ws["S5"] = "Ianuarie", 3.14, 4.92
    ws["Q6"], ws["R6"] = "Februarie", 10.23
    # ianuarie
    ws["A5"], ws["F5"], ws["G5"], ws["H5"], ws["I5"], ws["M5"] = "Ianuarie", 5914, 6832, 918, 3672, 96
    ws["A6"], ws["N6"] = 2.62, 251.52
    # aprilie, cu text în loc de preț
    ws["A11"], ws["F11"], ws["G11"], ws["H11"], ws["I11"], ws["M11"] = "Aprilie", 7804, 8159, 355, 1402.25, 703
    ws["A12"], ws["N12"] = "(real contor)        2,56", 1799.68
    wb.save(path)


def test_import_legacy_excel(tmp_path, repo):
    path = tmp_path / "vechi.xlsx"
    _legacy_workbook(path)
    report = import_workbook(repo, path)
    assert report.production_days == 3
    assert report.invoices == 2
    assert report.opening_balance == pytest.approx(7804.33)
    jan = repo.invoice("2026-01")
    assert (jan.index_start, jan.index_end, jan.buy_price) == (5914, 6832, 4.0)
    assert (jan.injected_kwh, jan.sell_price, jan.injected_lei) == (96, 2.62, 251.52)
    apr = repo.invoice("2026-04")
    assert apr.sell_price == pytest.approx(2.56)
    assert apr.buy_price == pytest.approx(3.95)
    assert repo.production_between(date(2026, 1, 1), date(2026, 1, 31))[date(2026, 1, 2)][0] == 4.92


def test_manual_values_survive_resync(repo):
    repo.upsert_production(date(2026, 5, 1), 10, source="manual")
    repo.upsert_production_many([(date(2026, 5, 1), 99), (date(2026, 5, 2), 20)], source="solarman")
    data = repo.production_between(date(2026, 5, 1), date(2026, 5, 2))
    assert data[date(2026, 5, 1)] == (10, "manual")
    assert data[date(2026, 5, 2)] == (20, "solarman")


def test_csv_formats(tmp_path):
    p = tmp_path / "p.csv"
    p.write_text("Data;Producție (kWh)\n31.05.2026;40,5\n2026-06-01;12\nTotal;52,5\n", encoding="utf-8")
    assert parse_csv(p) == [(date(2026, 5, 31), 40.5), (date(2026, 6, 1), 12.0)]


def test_parse_pasted_excel_column_row_and_gaps():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from solar_evidenta.ui.dialogs.paste_days import parse_pasted
    assert parse_pasted("31,5\r\n28\r\n\r\n12,25\r\n") == [31.5, 28.0, None, 12.25]
    assert parse_pasted("10\t11\t\t13\n") == [10.0, 11.0, None, 13.0]
