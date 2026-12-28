import os
from datetime import date, timedelta

import pytest

from solar_evidenta.core.calculations import summarize
from solar_evidenta.core.compare import compare
from solar_evidenta.core.meter_month import meter_month
from solar_evidenta.core.move_readings import candidates, MOVED_NOTE
from solar_evidenta.models import Invoice, MeterReading, MeterRegister

REGS = [MeterRegister(1, "import", "Consum", "import"), MeterRegister(2, "export", "Injectat", "export")]


def _prod(a, b, kwh):
    return {a + timedelta(days=i): kwh for i in range((b - a).days)}


def _r(d, v, reg=2):
    return MeterReading(reg, d, v)


def test_month_between_two_readings_is_split_by_production():
    prod = {**_prod(date(2026, 2, 1), date(2026, 3, 1), 10), **_prod(date(2026, 3, 1), date(2026, 4, 1), 30)}
    rs = [_r(date(2026, 2, 1), 1000), _r(date(2026, 4, 1), 2000)]
    feb = meter_month(rs, date(2026, 2, 1), date(2026, 3, 1), prod)
    mar = meter_month(rs, date(2026, 3, 1), date(2026, 4, 1), prod)
    assert feb.kwh + mar.kwh == pytest.approx(1000) and feb.estimated and mar.estimated
    assert feb.kwh == pytest.approx(1000 * 280 / 1210)
    assert meter_month([rs[0], _r(date(2026, 9, 1), 9000)], date(2026, 3, 1), date(2026, 4, 1), prod) is None


def test_totals_by_act_and_by_meter():
    prod = _prod(date(2026, 5, 1), date(2026, 7, 1), 40)               # mai 1240, iunie 1200
    inv = [Invoice(m, 0, 100, buy_price=4, injected_kwh=k, sell_price=2) for m, k in (("2026-05", 900), ("2026-06", 1000))]
    rs = [_r(date(2026, 5, 1), 5000), _r(date(2026, 6, 1), 6100), _r(date(2026, 7, 1), 7100)]
    rows = summarize(["2026-05", "2026-06", "2026-07"], prod, REGS, rs, inv, today=date(2026, 7, 5))
    c = compare(rows)
    assert (c.act.exported, c.meter.exported) == (1900, 2100)
    assert (c.act.direct, c.meter.direct) == (540, 340)
    assert (c.act.income, c.meter.income) == (3800, 4200)              # 200 kWh neplătiți × 2 lei
    assert c.act.gain == 3800 + 540 * 4 - 800 and c.meter.gain == 4200 + 340 * 4 - 800
    assert c.used.gain == 3800 + 340 * 4 - 800 == sum(s.gain_lei for s in rows[:2])
    assert [round(m.lei) for m in c.months] == [400, 0] and not c.import_metered
    may = c.months[0]
    assert (c.unpaid_kwh, c.unpaid_lei) == (200, 400) and c.meter.gain - c.unpaid_lei == c.used.gain
    assert may.meter.minus(may.act).exported == 200 and may.meter.minus(may.act).gain == 400 - 200 * 4
    assert sum(m.act.gain for m in c.months) == c.act.gain


def test_three_monthly_summaries_are_shown():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication
    from solar_evidenta.ui.pages.summary_compare import CompareView
    QApplication.instance() or QApplication([])
    inv = [Invoice("2026-05", 0, 100, buy_price=4, injected_kwh=900, sell_price=2)]
    rs = [_r(date(2026, 5, 1), 5000), _r(date(2026, 6, 1), 6100), _r(date(2026, 7, 1), 7100)]
    view = CompareView()
    view.set_rows(summarize(["2026-05", "2026-06"], _prod(date(2026, 5, 1), date(2026, 7, 1), 40), REGS, rs, inv,
                            today=date(2026, 7, 5)))
    assert "iunie 2026" in view.head.text()                            # are contor, dar nu are act
    last = view.totals.rowCount() - 1
    assert "200 kWh" in view.totals.item(last - 1, 0).text() and view.totals.item(last - 1, 2).text() == "400,00"
    assert view.totals.item(last, 2).text() == "1\u00a0960,00"        # 2 360 − 400
    got = []
    for i in (1, 2, 3):
        view.views.button(i).click()
        got.append((view.monthly.item(0, 2).text(), view.monthly.item(0, 8).text()))
    assert got == [("900,00", "+2\u00a0760,00"), ("1\u00a0100,00", "+2\u00a0360,00"), ("+200,00", "−400,00")]


def test_month_in_progress_counts_production_only_until_the_reading():
    rs = [_r(date(2026, 7, 1), 100), _r(date(2026, 7, 11), 400)]
    [s] = summarize(["2026-07"], _prod(date(2026, 7, 1), date(2026, 7, 21), 40), REGS, rs, [], today=date(2026, 7, 21))
    assert s.self_consumed_kwh == 100 and s.meter_export_kwh is None   # 10 zile × 40 − 300


def test_candidates_leave_out_values_computed_from_production():
    prod = _prod(date(2026, 1, 1), date(2026, 4, 1), 10)
    wrong = [_r(date(2026, 1, 1), 1000, 3), _r(date(2026, 2, 1), 1250, 3), _r(date(2026, 3, 1), 1530, 3),
             _r(date(2026, 4, 1), 1780, 3)]
    got = {c.reading.read_on.month: c for c in candidates(wrong, [_r(date(2026, 5, 1), 1700)], prod, [])}
    assert [got[m].suggested for m in (1, 2, 3, 4)] == [False, True, False, False]
    assert "calculată" in got[3].why and "mai mare decât contorul" in got[4].why


def test_move_and_undo_in_the_ui(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication
    from solar_evidenta.db.database import connect
    from solar_evidenta.db.repository import Repository
    from solar_evidenta.ui.pages import meter as mod
    from solar_evidenta.ui.pages.summary_compare import CompareView
    QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    app, export = repo.register_by_code("production"), repo.register_by_code("export")
    for d, v in ((date(2026, 5, 1), 5000), (date(2026, 6, 1), 6100), (date(2026, 7, 1), 7100)):
        repo.save_reading(MeterReading(app.id, d, v, "din Excel"))
    for d, v in _prod(date(2026, 5, 1), date(2026, 7, 1), 40).items():
        repo.upsert_production(d, v)
    page = mod.MeterTab(repo)
    page.refresh()
    assert not page.move_btn.isHidden() and page.undo_btn.isHidden()
    monkeypatch.setattr(mod.MoveReadingsDialog, "exec", lambda self: True)
    page._move_readings()
    moved = repo.readings(export.id)
    assert [r.value for r in moved] == [6100, 7100] and all(MOVED_NOTE in r.note for r in moved)
    page.refresh()
    assert not page.undo_btn.isHidden()
    monkeypatch.setattr(mod, "confirm", lambda *_: True)
    page._undo_move()
    assert not repo.readings(export.id) and [r.note for r in repo.readings(app.id)] == ["din Excel"] * 3
    view = CompareView()
    view.set_rows([])
    assert "nu se pot compara" in view.head.text() and view.stack.isHidden()


def test_three_charts_follow_the_chosen_measure():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication
    from solar_evidenta.core.compare import Comparison
    from solar_evidenta.ui.pages.compare_charts import CompareCharts
    QApplication.instance() or QApplication([])
    prod = _prod(date(2026, 5, 1), date(2026, 7, 1), 40)
    inv = [Invoice(m, 0, 100, buy_price=4, injected_kwh=k, sell_price=2) for m, k in (("2026-05", 900), ("2026-06", 1000))]
    rs = [_r(date(2026, 5, 1), 5000), _r(date(2026, 6, 1), 6100), _r(date(2026, 7, 1), 7100)]
    box = CompareCharts()
    box.set_result(compare(summarize(["2026-05", "2026-06"], prod, REGS, rs, inv, today=date(2026, 7, 5))))
    assert "+5" in box.charts[0].chart().title() and [round(v) for v in box.charts[2].values] == [-400, 0]
    box.measure.setCurrentIndex(4)                                     # dat în rețea
    assert [c.values for c in box.charts] == [[900, 1000], [1100, 1000], [200, 0]]
    assert box.charts[0].ay.max() == box.charts[1].ay.max() and len(box.charts[0].chart().axes()) == 2
    box.set_result(Comparison())
    assert box.box.isHidden() and "Nu e ce compara" in box.note.text()
