import os
from datetime import date

import pytest

from solar_evidenta.core.darkdays import dark_days

TODAY = date(2026, 12, 28)


def _data():
    return {date(2026, 12, 20): (0.0, "solarman"), date(2026, 12, 21): (0.4, "solarman"),
            date(2026, 12, 22): (1.0, "excel"), date(2026, 12, 23): (0.0, "dark"),
            date(2026, 12, 25): (3.0, "manual"), date(2026, 12, 26): (3.0, "solarman"),
            date(2026, 12, 27): (3.0, "solarman"), TODAY: (0.0, "solarman")}


def test_dark_days_kinds_and_today_is_ignored():
    got = dark_days(_data(), date(2026, 12, 20), TODAY, 1.0, today=TODAY)
    assert [(d.day.day, d.kind) for d in got] == [(20, "zero"), (21, "low"), (23, "zero"), (24, "missing")]


def test_dialog_lists_and_threshold_is_saved():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from solar_evidenta.db.database import connect
    from solar_evidenta.db.repository import Repository
    from solar_evidenta.ui.dialogs.dark_days import DarkDaysDialog
    app = QApplication.instance() or QApplication([])
    repo = Repository(connect(":memory:"))
    for d, (v, src) in {date(2025, 1, i): (float(i), "solarman") for i in range(1, 6)}.items():
        repo.upsert_production(d, v - 1, src)          # 0, 1, 2, 3, 4
    dlg = DarkDaysDialog(repo, 2025)
    assert [r.day.day for r in dlg.rows if r.kind != "missing"] == [1]
    dlg.threshold.setText("2,5")
    dlg.threshold.editingFinished.emit()
    assert [r.day.day for r in dlg.rows if r.kind != "missing"] == [3, 2, 1]
    assert repo.get_float_setting("dark_threshold_kwh") == 2.5
    chosen = []
    dlg.day_chosen.connect(chosen.append)
    dlg.table.setCurrentCell(dlg.table.rowCount() - 1, 0)
    dlg._go()
    assert chosen == [date(2025, 1, 1)] and app
