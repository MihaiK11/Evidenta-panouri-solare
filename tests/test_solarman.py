from datetime import date

from solar_evidenta.integrations.solarman import SolarmanClient, hash_password, parse_daily_items


class FakeResponse:
    def __init__(self, data):
        self.status_code, self._data, self.text = 200, data, ""

    def json(self):
        return self._data


class FakeSession:
    def __init__(self):
        self.calls = []

    def post(self, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append((url, params, json, headers))
        if url.endswith("/account/v1.0/token"):
            return FakeResponse({"success": True, "access_token": "T", "expires_in": 7200})
        if url.endswith("/station/v1.0/history"):
            start = date.fromisoformat(json["startTime"])
            end = date.fromisoformat(json["endTime"])
            items = [{"year": start.year, "month": start.month, "day": d, "generationValue": d * 1.5}
                     for d in range(start.day, end.day + 1)]
            return FakeResponse({"success": True, "stationDataItems": items})
        return FakeResponse({"success": True, "stationList": [{"id": 7, "name": "Casa"}]})


def test_password_is_sha256():
    assert hash_password("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_daily_production_chunks_by_month_and_authenticates():
    session = FakeSession()
    client = SolarmanClient("app", "secret", "a@b.c", "pw", session=session)
    rows = client.daily_production(7, date(2026, 1, 30), date(2026, 2, 2))
    assert [d for d, _ in rows] == [date(2026, 1, 30), date(2026, 1, 31), date(2026, 2, 1), date(2026, 2, 2)]
    history = [c for c in session.calls if c[0].endswith("history")]
    assert [(c[2]["startTime"], c[2]["endTime"]) for c in history] == [
        ("2026-01-30", "2026-01-31"), ("2026-02-01", "2026-02-02")]
    assert history[0][3]["Authorization"] == "bearer T"
    assert history[0][2]["timeType"] == 2
    # token cerut o singură dată
    assert sum(1 for c in session.calls if c[0].endswith("token")) == 1


def test_parse_skips_incomplete_items():
    rows = parse_daily_items([{"year": 2026, "month": 5, "day": 1, "generationValue": 40.7},
                              {"year": 2026, "month": 5}, {"year": 2026, "month": 5, "day": 2}])
    assert rows == [(date(2026, 5, 1), 40.7)]


def test_updater_versions_and_asset():
    from solar_evidenta.updater import is_newer, parse_version, release_from_json
    assert parse_version("v0.3.0") == (0, 3, 0)
    assert parse_version("1.2") == (1, 2, 0)
    assert is_newer("v0.10.0", "0.9.5") and not is_newer("0.3.0", "0.3.0")
    info = release_from_json({
        "tag_name": "v0.4.0", "body": "Noutăți", "html_url": "https://github.com/x/y/releases/v0.4.0",
        "assets": [{"name": "SolarEvidenta-portabil-0.4.0.zip", "browser_download_url": "z"},
                   {"name": "SolarEvidenta-Setup-0.4.0.exe", "browser_download_url": "u", "size": 10}]})
    assert (info.version, info.asset_name, info.asset_url) == ("0.4.0", "SolarEvidenta-Setup-0.4.0.exe", "u")
