"""Fereastra întreagă: meniul din stânga, „De făcut” și mărimea minimă."""
import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from solar_evidenta.core.periods import shift  # noqa: E402
from solar_evidenta.db.database import connect  # noqa: E402
from solar_evidenta.db.repository import Repository  # noqa: E402
from solar_evidenta.models import Invoice, InvoiceLine  # noqa: E402
from solar_evidenta.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    repo.set_setting("auto_update_check", "0")
    inv = Invoice(shift(f"{date.today():%Y-%m}", -2), injected_kwh=10, sell_price=2, lines=[InvoiceLine(0, 100, 3)])
    inv.normalize()
    repo.save_invoice(inv)
    w = MainWindow(repo)
    w.show()
    app.processEvents()
    yield w
    w.close()


def test_every_page_opens_and_fits_on_a_laptop(window):
    for key in window.nav:
        window.go_to(key)
        QApplication.processEvents()
        assert window.pages.currentWidget() is getattr(window, key) and window.nav[key].isChecked()
    size = window.minimumSizeHint()
    assert size.height() <= 640 and size.width() <= 1320, size


def test_todo_opens_the_missing_invoice(window):
    window.go_to("summary")
    [link] = [b for b in window.summary.todo_box.findChildren(QPushButton) if b.text().startswith("Factura pe")]
    link.click()
    last_month = shift(f"{date.today():%Y-%m}", -1)
    assert window.pages.currentWidget() is window.invoices
    assert window.invoices.month.value() == last_month and window.invoices._loaded_month is None
    assert window.invoices.lines_editor.rows[0]["start"].value() == 100      # continuă factura trecută


def test_size_is_remembered(window):
    window.close()
    assert window.repo.get_setting("window_geometry")
