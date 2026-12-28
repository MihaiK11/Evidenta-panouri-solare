from datetime import date, timedelta

from solar_evidenta.db.database import connect
from solar_evidenta.db.repository import Repository
from solar_evidenta.integrations.solarman import compare, sync_production


class FakeClient:
    def __init__(self, values):
        self.values, self.asked = values, None

    def daily_production(self, _station, start, end, progress=None):
        self.asked = (start, end)
        return [(d, v) for d, v in self.values.items() if start <= d <= end]


def _repo():
    return Repository(connect(":memory:"))


def test_compare_statuses_and_writes_nothing():
    repo = _repo()
    d = [date(2026, 5, i) for i in range(1, 9)]
    repo.upsert_production_many([(d[1], 10.0), (d[2], 11.0), (d[5], 9.0)], "excel")
    repo.upsert_production(d[3], 5.0, "manual")
    repo.upsert_production(d[4], 0.0, "dark")
    rows = [(d[0], 8.0), (d[1], 10.001), (d[2], 12.0), (d[3], 6.0), (d[4], 1.5), (d[5], 0.0)]
    r = compare(repo, rows, d[0], d[7])
    assert [c.status for c in r.changes] == ["new", "same", "changed", "kept", "dark", "zero"]
    assert r.missing == [d[6], d[7]]
    assert repo.production_between(d[2], d[2])[d[2]] == (11.0, "excel")


def test_sync_reports_and_refetches_dark_days():
    repo = _repo()
    today = date(2026, 12, 23)
    repo.upsert_production(date(2026, 12, 2), 12.78, "excel")
    repo.upsert_production_many([(date(2026, 12, i), 0.0) for i in range(3, 23)], "dark")
    client = FakeClient({date(2026, 12, 2) + timedelta(days=i): 1.0 + i for i in range(22)})
    r = sync_production(repo, client, 1, until=today)
    assert client.asked == (date(2026, 11, 29), today)
    assert len(r.of("dark")) == 20 and len(r.of("new")) == 1 and len(r.of("changed")) == 1
    assert repo.production_between(date(2026, 12, 10), date(2026, 12, 10))[date(2026, 12, 10)] == (9.0, "solarman")


def test_replace_all_can_be_switched_off():
    import os

    import pytest
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from solar_evidenta.ui.dialogs.solarman import PeriodDialog, SyncDialog
    app = QApplication.instance() or QApplication([])
    repo = _repo()
    d = [date(2026, 5, i) for i in range(1, 5)]
    repo.upsert_production(d[1], 11.0, "excel")
    repo.upsert_production(d[2], 5.0, "manual")
    repo.upsert_production(d[3], 9.0, "excel")
    report = compare(repo, [(d[0], 8.0), (d[1], 12.0), (d[2], 6.0), (d[3], 0.0)], d[0], d[3])
    on, off = (SyncDialog(report, True, replace_all=x) for x in (True, False))
    assert on.rows_to_save() == [(d[0], 8.0), (d[1], 12.0), (d[2], 6.0)]
    assert off.rows_to_save() == [(d[0], 8.0)]
    on.take_changed.setChecked(False)
    on.take_zero.setChecked(True)
    assert on.rows_to_save() == [(d[0], 8.0), (d[2], 6.0), (d[3], 0.0)]
    assert PeriodDialog(None).replace_all.isChecked() and not PeriodDialog(None, False).replace_all.isChecked()
    assert app


def test_small_visible_difference_is_replaced():
    repo, day = _repo(), date(2026, 12, 24)
    repo.upsert_production(day, 1.55, "solarman")
    assert compare(repo, [(day, 1.58)], day, day).changes[0].status == "changed"
    sync_production(repo, FakeClient({day: 1.56}), 1, until=date(2026, 12, 25))
    assert repo.production_between(day, day)[day][0] == 1.56
