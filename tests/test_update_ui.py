"""Actualizarea, prin fereastra reală: mesajele trebuie arătate pe firul interfeței."""
import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from solar_evidenta import updater  # noqa: E402
from solar_evidenta.db.database import connect  # noqa: E402
from solar_evidenta.db.repository import Repository  # noqa: E402
from solar_evidenta.ui import main_window as mw  # noqa: E402

NEW = updater.ReleaseInfo("99.0.0", "v99.0.0", "", "SolarEvidenta-Setup-99.0.0.exe", "u", 1, "p")
OLD = updater.ReleaseInfo("0.0.1", "v0.0.1", "", None, None, None, "p")


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    shown = []

    def record(kind):
        def f(*args, **_kw):
            shown.append((kind, threading.get_ident(), args[-1] if args else ""))
            return 0
        return f
    monkeypatch.setattr(mw.QMessageBox, "exec", record("box"))
    monkeypatch.setattr(mw.QMessageBox, "warning", record("warning"))
    monkeypatch.setattr(mw.QMessageBox, "information", record("information"))
    repo = Repository(connect(tmp_path / "t.db"))
    repo.set_setting("auto_update_check", "0")
    w = mw.MainWindow(repo)

    def wait(n=1):
        end = time.time() + 5
        while (len(shown) < n or w._upd_thread is not None) and time.time() < end:
            app.processEvents()
            time.sleep(0.005)
        return shown
    yield w, shown, wait
    w._stop_thread()
    w.close()
    repo.conn.close()


def _raise(*_a, **_k):
    raise updater.UpdateError("fără internet")


@pytest.mark.parametrize("answer, kind", [(lambda *_: NEW, "box"), (lambda *_: OLD, "information"),
                                          (_raise, "warning"), (lambda *_: 1 / 0, "warning")])
def test_manual_check_always_shows_a_message(window, monkeypatch, answer, kind):
    w, _shown, wait = window
    monkeypatch.setattr(updater, "check_latest", answer)
    w.check_updates(silent=False)
    [(got, thread, _)] = wait()
    assert got == kind and thread == threading.get_ident()
    assert w._upd_thread is None
    assert w.repo.get_setting("skip_version") is None


def test_manual_click_during_startup_check_is_not_ignored(window, monkeypatch):
    w, _shown, wait = window
    monkeypatch.setattr(updater, "check_latest", lambda *_: (time.sleep(0.2), OLD)[1])
    w.check_updates(silent=True)
    w.check_updates(silent=False)
    assert wait()[0][0] == "information"


def test_download_runs_installer_from_ui(window, monkeypatch):
    w, _shown, wait = window
    started = []

    def fake_download(info, progress):
        progress(50, 100)
        return "/tmp/setup.exe"
    monkeypatch.setattr(updater, "download", fake_download)
    monkeypatch.setattr(updater, "run_installer", started.append)
    w._download_update(NEW)
    assert wait()[0][:2] == ("information", threading.get_ident())
    assert started == ["/tmp/setup.exe"]
