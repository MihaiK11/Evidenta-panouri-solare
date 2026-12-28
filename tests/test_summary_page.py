import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from solar_evidenta.db.database import connect  # noqa: E402
from solar_evidenta.db.repository import Repository  # noqa: E402
from solar_evidenta.models import Invoice, InvoiceLine  # noqa: E402
from solar_evidenta.ui.pages.summary import SummaryTab  # noqa: E402


@pytest.fixture
def page():
    QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    for i, month in enumerate(["2024-11", "2024-12", "2025-01"]):
        inv = Invoice(month, injected_kwh=100, sell_price=4, lines=[InvoiceLine(i * 100, (i + 1) * 100, 3)])
        inv.normalize()
        repo.save_invoice(inv)
    p = SummaryTab(repo)
    p.refresh()
    return p


def _press(page, key):
    page.period.buttons[key].click()


def test_all_years(page):
    page.year.set_year(0)
    assert page.all_years and page.period.isHidden()
    assert page.gain.value.text().startswith("+300,00") and "noiembrie 2024" in page.gain.title.text()
    assert page.ax.categories()[:2] == ["2024", "2025"]
    page.refresh()
    assert page.all_years                                  # rămâne ales la reîmprospătare


def test_month_buttons_choose_and_go_back(page):
    page.year.set_year(2024)
    assert [k for k, b in page.period.buttons.items() if b.isEnabled()] == ["year", "m11", "m12", "q4"]
    _press(page, "m11")
    assert page.gain.value.text().startswith("+100,00") and "noiembrie 2024" in page.gain.title.text()
    assert not page.invoice_btn.isHidden() and "+100,00 lei" in page.explain.text()
    opened = []
    page.navigate.connect(lambda x: opened.append((x.page, x.month)))
    page.invoice_btn.click()
    assert opened == [("invoices", "2024-11")]
    _press(page, "m11")                                     # încă un click: tot anul
    assert page.period.key == "year" and page.period.buttons["year"].isChecked() and page.invoice_btn.isHidden()
    _press(page, "q4")
    assert page.gain.value.text().startswith("+200,00")
    _press(page, "m12")
    page.year.set_year(2025)                                # decembrie 2025 nu are date
    assert page.period.key == "year" and page.gain.value.text().startswith("+100,00")


def test_explanations_are_last_and_list_what_to_check(page, monkeypatch):
    from datetime import date
    from solar_evidenta.core.calculations import summarize
    from solar_evidenta.ui.dialogs.adjustments import month_html
    from solar_evidenta.ui.pages import summary as mod
    prod = {date(2024, m, d): 50 for m, n in ((6, 30), (7, 31)) for d in range(1, n + 1)}
    inv = [Invoice(m, 0, 10, buy_price=2, injected_kwh=k, sell_price=1) for m, k in (("2024-06", 1200), ("2024-07", 1650))]
    jun, jul = summarize(["2024-06", "2024-07"], prod, [], [], inv, today=date(2024, 8, 5))
    assert jul.self_raw_kwh == -100 and jun.self_raw_kwh == 300 and jul.self_unsolved_kwh == 0
    assert "−100,00 kWh" in month_html(jul) and "Am pus 0" in month_html(jul) and "de pe factură" in month_html(jul)
    [may] = summarize(["2024-07"], {date(2024, 7, 1): 50}, [], [], inv[1:], today=date(2024, 8, 5))
    assert "nu se știe" in month_html(may) and "30 de zile" in month_html(may)

    monkeypatch.setattr(mod, "summarize_from_repo",
                        lambda _repo, months: summarize(months, prod, [], [], inv, today=date(2024, 8, 5)))
    page.year.set_year(2024)
    page.refresh()
    tabs = [page.lower.tabText(i) for i in range(page.lower.count())]
    assert len(tabs) == 3 and tabs[-1].startswith("Grafic și explicații  ⚠")
    text = page.explain.text()
    assert "Iulie 2024" in text and "mai mult decât s-a produs" in text and "Ce înseamnă cifrele" in text
    # fără contor: sumarul după act se vede oricum
    assert page.compare.stack.currentIndex() == 1 and not page.compare.views.button(0).isEnabled()
    t = page.compare.monthly
    assert t.item(0, 0).text() == "Iunie 2024" and t.item(1, 3).text() == "0,00 *" and "Diferența" in t.item(1, 3).toolTip()
    assert t.item(2, 8).text() + " lei" == page.gain.value.text()          # același total ca în card
