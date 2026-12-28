import os

import pytest

from solar_evidenta.core.periods import group, month_range, shift
from solar_evidenta.models import Invoice, InvoiceLine, MonthSummary


def test_month_range_and_shift():
    assert month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert month_range("2026-02", "2026-01") == []
    assert shift("2026-01", -11) == "2025-02" and shift("2025-12", 1) == "2026-01"


def test_group_totals_and_prices():
    rows = [MonthSummary("2025-12", cost_lei=400, consumed_kwh=100),
            MonthSummary("2026-01", cost_lei=600, consumed_kwh=120, income_lei=50),
            MonthSummary("2026-02", consumed_kwh=80)]
    assert [g.label for g in group(rows, "year")] == ["2025", "2026"]
    assert [g.label for g in group(rows, "quarter")] == ["Trim. IV 2025", "Trim. I 2026"]
    y26 = group(rows, "year")[1]
    assert y26.total("cost_lei") == 600 and y26.total("gain_lei") is None
    assert y26.price("cost_lei", "consumed_kwh") == 5        # februarie n-are cost, deci nu intră


@pytest.fixture
def tab():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from solar_evidenta.db.database import connect
    from solar_evidenta.db.repository import Repository
    from solar_evidenta.ui.pages.money import MoneyTab
    QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    for i, month in enumerate(["2024-11", "2024-12", "2025-01", "2025-02"]):
        inv = Invoice(month, injected_kwh=100, sell_price=2, lines=[InvoiceLine(i * 100, (i + 1) * 100, 3)])
        inv.normalize()
        repo.save_invoice(inv)
    t = MoneyTab(repo)
    t.refresh()
    return t


def _table(t):
    return [[t.table.item(r, c).text() for c in range(t.table.columnCount())] for r in range(t.table.rowCount())]


def test_all_period_custom_period_and_single_measure(tab):
    tab.preset.setCurrentIndex(tab.preset.findData("all"))
    assert len(tab.rows) == 4 and tab.cards["cost"].value.text() == "1\u00a0200,00 lei"
    assert tab.cards["cash"].value.text() == "−400,00 lei"
    tab.start.setValue("2024-12")
    tab.end.setValue("2025-01")
    assert tab.preset.currentData() == "custom" and [s.month for s in tab.rows] == ["2024-12", "2025-01"]
    tab._pick("cash")
    assert _table(tab)[-2:] == [["Ianuarie 2025", "200,00", "300,00", "−100,00", "−200,00"],
                                ["Total", "400,00", "600,00", "−200,00", "−200,00"]]
    tab.refresh()                                   # schimbarea tab-ului păstrează alegerea
    assert tab.start.value() == "2024-12" and tab.shown == "cash" and len(tab.rows) == 2
    tab.by.setCurrentIndex(2)
    tab._pick("cost")
    assert _table(tab) == [["2024", "100", "3,00", "300,00", "300,00"], ["2025", "100", "3,00", "300,00", "600,00"],
                           ["Total", "200", "3,00", "600,00", "600,00"]]
    tab._pick("cost")
    assert tab.shown == "all"


def test_start_after_end_moves_the_other_end(tab):
    tab.preset.setCurrentIndex(tab.preset.findData("2024"))
    tab.start.setValue("2025-02")
    assert tab.end.value() == "2025-02" and len(tab.rows) == 1


def test_chart_labels_follow_the_period(tab):
    tab.preset.setCurrentIndex(tab.preset.findData("all"))
    assert tab.ax.categories() == ["Noi 24", "Dec 24", "Ian 25", "Feb 25"] and len(tab.chart.axes()) == 2
    tab.by.setCurrentIndex(2)
    assert tab.ax.categories() == ["2024", "2025"]
