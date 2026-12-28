import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from solar_evidenta.db.database import connect  # noqa: E402
from solar_evidenta.db.repository import Repository  # noqa: E402
from solar_evidenta.models import MeterReading  # noqa: E402
from solar_evidenta.ui.pages import meter as meter_tab  # noqa: E402
from solar_evidenta.ui.widgets import NumField  # noqa: E402

D1, D2, D3 = date(2026, 11, 1), date(2026, 12, 1), date(2026, 12, 23)


@pytest.fixture
def tab(monkeypatch):
    QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    imp, exp = (repo.register_by_code(c).id for c in ("import", "export"))
    for d, a, b in ((D1, 9007, 24551), (D2, 9308, 24700.5), (D3, 9760.718, 24907.782)):
        repo.save_reading(MeterReading(imp, d, a, "nota" if d == D3 else None))
        repo.save_reading(MeterReading(exp, d, b))
    asked = []
    monkeypatch.setattr(meter_tab, "confirm", lambda _p, _t, text: asked.append(text) or True)
    t = meter_tab.MeterTab(repo)
    t.refresh()
    t.asked, t.imp, t.exp = asked, imp, exp
    return t


def _values(tab, day):
    return {r.register_id: r.value for r in tab.repo.readings() if r.read_on == day}


def _card(tab, reg_id):
    return next(c for c in tab.cards if c.reg.id == reg_id)


def test_num_field_keeps_all_digits():
    QApplication.instance() or QApplication([])
    f = NumField()
    for v in (24907.782, 140000, 123456.78, 0, 4.08821):
        f.setValue(v)
        assert f.value() == v


def test_edit_keeps_untouched_values_exact(tab):
    tab._edit_day(D3)
    assert _card(tab, tab.exp).field.value() == 24907.782 and tab.note.text() == "nota"
    _card(tab, tab.imp).field.setText("9761,5")
    tab._save()
    assert _values(tab, D3) == {tab.imp: 9761.5, tab.exp: 24907.782}
    assert tab._editing is None and not tab._dirty and not tab.asked


def test_move_to_other_date_and_clear_one_value(tab):
    tab._edit_day(D2)
    tab._set_date(date(2026, 12, 2))
    tab._date_changed(None)
    _card(tab, tab.exp).field.clear()
    tab._save()
    assert _values(tab, D2) == {} and _values(tab, date(2026, 12, 2)) == {tab.imp: 9308}


def test_unsaved_text_survives_refresh_and_warnings(tab):
    tab._edit_day(D2)
    _card(tab, tab.imp).field.setText("9999")        # mai mare decât citirea următoare
    tab.refresh()
    assert _card(tab, tab.imp).field.text() == "9999" and tab._editing == D2
    assert "mai mare" in _card(tab, tab.imp).problem()
    tab._save()
    assert "mai mare" in tab.asked[-1]


def test_new_entry_on_existing_date_does_not_erase_other_register(tab):
    _card(tab, tab.imp).field.setText("9310")
    tab._set_date(D2)
    tab._date_changed(None)
    assert tab._editing is None
    tab._save()
    assert _values(tab, D2) == {tab.imp: 9310, tab.exp: 24700.5}


def test_delete_day(tab):
    tab._delete_day(D1)
    assert _values(tab, D1) == {} and tab._days == [D3, D2]
