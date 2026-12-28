"""Client pentru SOLARMAN OpenAPI (contul din aplicația SOLARMAN Smart).

Ca să funcționeze ai nevoie de un appId + appSecret de la Solarman — se cer
gratuit prin e-mail la service@solarmanpv.com (detalii în docs/solarman-api.md).

Fluxul:
  1. POST /account/v1.0/token   -> access_token (parola se trimite ca SHA-256)
  2. POST /station/v1.0/list    -> lista centralelor (stationId)
  3. POST /station/v1.0/history -> producția pe zile (timeType = 2)
"""
from __future__ import annotations

import calendar
import hashlib
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import requests

DEFAULT_BASE_URL = "https://globalapi.solarmanpv.com"


class SolarmanError(RuntimeError):
    pass


@dataclass
class Station:
    id: int
    name: str
    capacity_kwp: float | None = None


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


class SolarmanClient:
    def __init__(self, app_id: str, app_secret: str, email: str, password: str,
                 base_url: str = DEFAULT_BASE_URL, timeout: float = 20.0,
                 session: requests.Session | None = None):
        self.app_id = app_id.strip()
        self.app_secret = app_secret.strip()
        self.email = email.strip()
        self._password_hash = hash_password(password)
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self._token: str | None = None
        self._token_expires: float = 0.0

    # --- infrastructură -------------------------------------------------
    def _post(self, path: str, body: dict, auth: bool = True) -> dict:
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = f"bearer {self.token()}"
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.post(url, params={"appId": self.app_id, "language": "en"},
                                     json=body, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise SolarmanError(f"Nu mă pot conecta la Solarman: {exc}") from exc
        if resp.status_code != 200:
            raise SolarmanError(f"Solarman a răspuns cu HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        if data.get("success") is False:
            raise SolarmanError(f"Solarman: {data.get('msg') or 'eroare necunoscută'} (cod {data.get('code')})")
        return data

    def token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        data = self._post("/account/v1.0/token", {
            "appSecret": self.app_secret,
            "email": self.email,
            "password": self._password_hash,
        }, auth=False)
        token = data.get("access_token")
        if not token:
            raise SolarmanError("Solarman nu a întors un token — verifică appId, appSecret, e-mailul și parola.")
        self._token = token
        self._token_expires = time.time() + float(data.get("expires_in") or 3600)
        return token

    # --- API --------------------------------------------------------------
    def list_stations(self) -> list[Station]:
        data = self._post("/station/v1.0/list", {"page": 1, "size": 50})
        out = []
        for s in data.get("stationList") or []:
            out.append(Station(id=int(s["id"]), name=s.get("name") or str(s["id"]),
                               capacity_kwp=s.get("installedCapacity")))
        return out

    def daily_production(self, station_id: int, start: date, end: date,
                         progress=None) -> list[tuple[date, float]]:
        """Producția pe zile între start și end (inclusiv), în kWh."""
        out: list[tuple[date, float]] = []
        chunks = list(_month_chunks(start, end))
        for i, (chunk_start, chunk_end) in enumerate(chunks, start=1):
            data = self._post("/station/v1.0/history", {
                "stationId": station_id,
                "timeType": 2,  # 1 = intraday, 2 = zile, 3 = luni, 4 = ani
                "startTime": chunk_start.isoformat(),
                "endTime": chunk_end.isoformat(),
            })
            out.extend(parse_daily_items(data.get("stationDataItems") or []))
            if progress:
                progress(i, len(chunks))
        return [(d, v) for d, v in out if start <= d <= end]


def parse_daily_items(items: list[dict]) -> list[tuple[date, float]]:
    """Transformă stationDataItems în (zi, kWh). Ignoră elementele incomplete."""
    out = []
    for item in items:
        try:
            d = date(int(item["year"]), int(item["month"]), int(item["day"]))
        except (KeyError, TypeError, ValueError):
            continue
        value = item.get("generationValue")
        if value is None:
            continue
        out.append((d, round(float(value), 3)))
    return out


def _month_chunks(start: date, end: date):
    cur = start
    while cur <= end:
        last = date(cur.year, cur.month, calendar.monthrange(cur.year, cur.month)[1])
        yield cur, min(last, end)
        cur = last + timedelta(days=1)


SAME_KWH = 0.005     # sub atât nu se vede la 2 zecimale; orice diferență vizibilă se înlocuiește


@dataclass
class DayChange:
    day: date
    new: float
    old: float | None
    old_source: str | None
    status: str      # new | dark (era „fără lumină”) | changed | same | kept (scrisă de mână)
                     # | zero (Solarman trimite 0, dar aici e o valoare — de obicei loggerul n-avea net)


@dataclass
class SyncReport:
    """Ce a venit din Solarman, zi de zi, față de ce era în aplicație."""
    start: date
    end: date
    changes: list[DayChange] = field(default_factory=list)
    missing: list[date] = field(default_factory=list)    # zile trecute fără date nici aici, nici acolo

    def of(self, *statuses: str) -> list[DayChange]:
        return [c for c in self.changes if c.status in statuses]


def compare(repo, rows: list[tuple[date, float]], start: date, end: date) -> SyncReport:
    """Compară fără să scrie nimic."""
    existing = repo.production_between(start, end)
    report = SyncReport(start, end)
    for day, kwh in sorted(dict(rows).items()):
        old, source = existing.get(day, (None, None))
        if old is None:
            status = "new"
        elif abs(old - kwh) < SAME_KWH:
            status = "same"
        elif kwh == 0 and old > 0 and source != "solarman":
            status = "zero"
        elif source == "manual":
            status = "kept"
        else:
            status = "dark" if source == "dark" else "changed"
        report.changes.append(DayChange(day, kwh, old, source, status))
    got = {c.day for c in report.changes} | set(existing)
    d = start
    while d <= end and d < date.today():
        if d not in got:
            report.missing.append(d)
        d += timedelta(days=1)
    return report


def sync_production(repo, client: SolarmanClient, station_id: int,
                    since: date | None = None, until: date | None = None) -> SyncReport:
    """Aduce producția lipsă din Solarman în baza de date și spune ce a făcut.

    Implicit reia ultimele 3 zile deja sincronizate (Solarman le mai corectează)
    și nu suprascrie valorile corectate manual. Zilele marcate „fără lumină” nu
    contează ca sincronizate, deci sunt cerute din nou.
    """
    until = until or date.today()
    if since is None:
        last = repo.last_production_day(source="solarman") or repo.last_production_day(exclude="dark")
        since = (last - timedelta(days=3)) if last else date(until.year, 1, 1)
        since = min(since, until)
    rows = client.daily_production(station_id, since, until)
    report = compare(repo, rows, since, until)
    repo.upsert_production_many([(c.day, c.new) for c in report.of("new", "dark", "changed")], source="solarman")
    return report
