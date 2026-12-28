"""Lucruri lungi (Solarman, actualizări) pe alt fir, ca fereastra să nu înghețe."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .. import updater
from ..config import db_path
from ..integrations.solarman import compare, SolarmanError, sync_production


class SyncWorker(QObject):
    """Rulează sincronizarea Solarman pe alt fir, ca fereastra să nu înghețe."""
    finished = Signal(object)     # SyncReport
    progress = Signal(int, int)
    failed = Signal(str)

    def __init__(self, client, station_id: int, period=None):
        super().__init__()
        self.client, self.station_id, self.period = client, station_id, period

    def run(self) -> None:
        try:
            # conexiune SQLite separată: obiectele sqlite nu se pot folosi între fire
            from ..db import Repository, connect      # noqa: PLC0415
            repo = Repository(connect(db_path()))
            if self.period:      # doar aduce și compară; salvarea se face după confirmare
                start, end = self.period
                rows = self.client.daily_production(self.station_id, start, end,
                                                    progress=lambda a, b: self.progress.emit(a, b))
                self.finished.emit(compare(repo, rows, start, end))
            else:
                self.finished.emit(sync_production(repo, self.client, self.station_id))
        except SolarmanError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Eroare neașteptată: {exc}")


class UpdateWorker(QObject):
    """Verifică (și, la cerere, descarcă) o versiune nouă, pe alt fir."""
    found = Signal(object)        # ReleaseInfo
    progress = Signal(int, int)
    downloaded = Signal(str)
    failed = Signal(str)

    def __init__(self, repo_name: str, info=None):
        super().__init__()
        self.repo_name, self.info = repo_name, info

    def check(self) -> None:
        try:
            self.found.emit(updater.check_latest(self.repo_name))
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 — utilizatorul trebuie să vadă ceva, orice s-ar întâmpla
            self.failed.emit(f"Eroare neașteptată: {exc}")

    def download(self) -> None:
        try:
            path = updater.download(self.info, progress=lambda a, b: self.progress.emit(a, b))
            self.downloaded.emit(str(path))
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Eroare neașteptată: {exc}")
