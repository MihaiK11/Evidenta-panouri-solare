import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from solar_evidenta.db.database import connect  # noqa: E402
from solar_evidenta.db.repository import Repository  # noqa: E402
from solar_evidenta.models import Invoice, InvoiceLine  # noqa: E402
from solar_evidenta.ui.pages import invoices as it  # noqa: E402
from solar_evidenta.ui.pages.invoice_lines import complete_period  # noqa: E402
from solar_evidenta.ui.widgets import parse_num  # noqa: E402


@pytest.mark.parametrize("text, value", [
    ("4,99", 4.99), ("4.99", 4.99), ("1 583,40", 1583.4), ("1.583,40", 1583.4), ("1,583.40", 1583.4),
    ("1230,55 lei", 1230.55), ("-5", -5), ("1.234.567", 1234567), ("4,5o", None), ("", None), ("nan", None)])
def test_parse_num(text, value):
    assert parse_num(text) == value


def test_complete_period():
    assert complete_period("31.10–26.11", "2026-11") == "31.10.2026–26.11.2026"
    assert complete_period("31.10.2025–26.11.2025", "2026-11") == "31.10.2025–26.11.2025"
    assert complete_period("30.11-31.12", "2026-12") == "30.11.2026-31.12.2026"
    assert complete_period("27.12–31.01", "2027-01") == "27.12.2026–31.01.2027"
    assert complete_period("tarif nou", "2027-01") == "tarif nou"


@pytest.fixture
def tab(monkeypatch):
    QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    inv = Invoice("2025-10", injected_kwh=390, sell_price=4.06, lines=[InvoiceLine(8800, 9007, 3.95)])
    inv.normalize()
    repo.save_invoice(inv)
    asked = []
    monkeypatch.setattr(it, "confirm", lambda _p, _t, text: asked.append(text) or asked.answer)
    asked = type("L", (list,), {"answer": True})()
    t = it.InvoicesTab(repo)
    t.refresh()
    t.new_invoice()
    t.asked = asked
    return t


def _row(tab, i=0):
    return tab.lines_editor.rows[i]


def test_bad_number_says_which_field_and_does_not_save(tab):
    _row(tab)["end"].setText("93o8")
    tab._save()
    assert not tab.error_label.isHidden()
    assert "Index sfârșit" in tab.error_label.text() and "93o8" in tab.error_label.text()
    assert tab.repo.invoice("2025-11") is None
    _row(tab)["end"].setText("9308")
    assert tab.error_label.isHidden()
    tab._save()
    assert tab.repo.invoice("2025-11").consumed_kwh == 301
    assert "Am salvat factura pe noiembrie 2025" in tab.mode_label.text() and not tab.asked


def test_end_below_start_and_incomplete_second_row(tab):
    _row(tab)["end"].setText("900")
    tab.lines_editor.add_row()
    tab._save()
    text = tab.error_label.text()
    assert "Rândul 1, Index sfârșit (900) e mai mic" in text and "Rândul 2, Index sfârșit: lipsește" in text
    assert _row(tab, 1)["end"].property("invalid")


def test_empty_invoice_is_refused(tab):
    tab._save()
    assert "Nu e completat nimic" in tab.error_label.text() and tab.repo.invoice("2025-11") is None


def test_lost_index_is_announced(tab):
    tab.inputs["injected_kwh"].setText("245")
    tab.asked.answer = False
    tab._save()
    assert "NU se salvează" in tab.asked[-1] and tab.repo.invoice("2025-11") is None
    assert tab.inputs["injected_kwh"].value() == 245


def test_year_can_be_typed(tab):
    _row(tab)["end"].setText("9308")
    line = tab.month.year.lineEdit()
    line.setText("2023")
    line.editingFinished.emit()
    assert tab.month.value() == "2023-11" and _row(tab)["end"].value() == 9308
    line.setText("abcd")
    line.editingFinished.emit()
    assert line.text() == "2023" and tab.month.value() == "2023-11"
    tab._save()
    assert tab.repo.invoice("2023-11").index_end == 9308


def test_future_month_is_questioned(tab):
    _row(tab)["end"].setText("9308")
    tab.month.year.set_year(date.today().year + 2)
    tab._save()
    assert "viitor" in tab.asked[-1]
