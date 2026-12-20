"""Import producție zilnică dintr-un CSV (de ex. exportat din SOLARMAN sau scris de mână).

Acceptă: separator ; , sau tab; datele ca 2026-05-31, 31.05.2026 sau 31/05/2026;
valoarea în kWh cu punct sau virgulă. Prima coloană cu dată și prima coloană
numerică de după ea sunt folosite; rândurile care nu se potrivesc sunt sărite.
"""
from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%Y.%m.%d")


def parse_date(text: str) -> date | None:
    text = text.strip().split(" ")[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_number(text: str) -> float | None:
    text = text.strip().replace("\u00a0", "").replace(" ", "")
    if not re.fullmatch(r"-?\d+([.,]\d+)?", text):
        return None
    return float(text.replace(",", "."))


def parse_csv(path: Path | str) -> list[tuple[date, float]]:
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";"
    rows = []
    for record in csv.reader(raw.splitlines(), dialect):
        day, value = None, None
        for cell in record:
            if day is None:
                day = parse_date(cell)
            elif value is None:
                value = parse_number(cell)
        if day and value is not None:
            rows.append((day, value))
    return rows


def import_csv(repo, path: Path | str) -> int:
    return repo.upsert_production_many(parse_csv(path), source="csv")
