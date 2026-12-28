"""Tot accesul la baza de date trece pe aici (UI-ul nu scrie SQL)."""
from __future__ import annotations

import re
import sqlite3
from datetime import date

from ..models import Invoice, InvoiceLine, MeterReading, MeterRegister


def _d(value: str) -> date:
    return date.fromisoformat(value)


class Repository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # --- setări --------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row and row["value"] is not None else default

    def set_setting(self, key: str, value: str | None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_float_setting(self, key: str, default: float = 0.0) -> float:
        raw = self.get_setting(key)
        try:
            return float(raw) if raw not in (None, "") else default
        except ValueError:
            return default

    # --- producție zilnică ---------------------------------------------
    def upsert_production(self, day: date, kwh: float, source: str = "manual") -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO daily_production (day, kwh, source) VALUES (?, ?, ?) "
                "ON CONFLICT(day) DO UPDATE SET kwh = excluded.kwh, source = excluded.source, "
                "updated_at = datetime('now')",
                (day.isoformat(), float(kwh), source),
            )

    def upsert_production_many(self, rows: list[tuple[date, float]], source: str,
                               overwrite_manual: bool = False) -> int:
        """Inserează mai multe zile. Valorile corectate manual nu se suprascriu implicit."""
        count = 0
        with self.conn:
            for day, kwh in rows:
                if not overwrite_manual:
                    existing = self.conn.execute(
                        "SELECT source FROM daily_production WHERE day = ?", (day.isoformat(),)
                    ).fetchone()
                    if existing and existing["source"] == "manual" and source != "manual":
                        continue
                self.conn.execute(
                    "INSERT INTO daily_production (day, kwh, source) VALUES (?, ?, ?) "
                    "ON CONFLICT(day) DO UPDATE SET kwh = excluded.kwh, source = excluded.source, "
                    "updated_at = datetime('now')",
                    (day.isoformat(), float(kwh), source),
                )
                count += 1
        return count

    def delete_production(self, day: date) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM daily_production WHERE day = ?", (day.isoformat(),))

    def production_between(self, start: date, end: date) -> dict[date, tuple[float, str]]:
        rows = self.conn.execute(
            "SELECT day, kwh, source FROM daily_production WHERE day BETWEEN ? AND ? ORDER BY day",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        return {_d(r["day"]): (r["kwh"], r["source"]) for r in rows}

    def first_production_day(self) -> date | None:
        row = self.conn.execute("SELECT MIN(day) AS d FROM daily_production").fetchone()
        return _d(row["d"]) if row and row["d"] else None

    def first_month(self) -> str | None:
        """Prima lună cu factură sau cu producție: „toată perioada” începe de aici."""
        row = self.conn.execute("SELECT MIN(m) AS m FROM (SELECT MIN(month) AS m FROM invoices "
                                "UNION ALL SELECT MIN(substr(day, 1, 7)) FROM daily_production)").fetchone()
        return row["m"]

    def last_production_day(self, source: str | None = None, exclude: str | None = None) -> date | None:
        sql = "SELECT MAX(day) AS d FROM daily_production"
        args: tuple = ()
        if source:
            sql += " WHERE source = ?"
            args = (source,)
        elif exclude:
            sql += " WHERE source <> ?"
            args = (exclude,)
        row = self.conn.execute(sql, args).fetchone()
        return _d(row["d"]) if row and row["d"] else None

    # --- registre și citiri contor --------------------------------------
    def registers(self, only_active: bool = False) -> list[MeterRegister]:
        sql = "SELECT * FROM meter_registers"
        if only_active:
            sql += " WHERE active = 1"
        sql += " ORDER BY sort, id"
        return [
            MeterRegister(r["id"], r["code"], r["name"], r["kind"], bool(r["active"]), r["sort"])
            for r in self.conn.execute(sql)
        ]

    def add_register(self, name: str, kind: str) -> int:
        base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "registru"
        code, n = base, 2
        while self.conn.execute("SELECT 1 FROM meter_registers WHERE code = ?", (code,)).fetchone():
            code, n = f"{base}_{n}", n + 1
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO meter_registers (code, name, kind, sort) "
                "VALUES (?, ?, ?, (SELECT COALESCE(MAX(sort), 0) + 1 FROM meter_registers))",
                (code, name, kind),
            )
        return int(cur.lastrowid)

    def update_register(self, reg: MeterRegister) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE meter_registers SET name = ?, kind = ?, active = ? WHERE id = ?",
                (reg.name, reg.kind, int(reg.active), reg.id),
            )

    def register_by_code(self, code: str) -> MeterRegister | None:
        return next((r for r in self.registers() if r.code == code), None)

    def save_reading(self, reading: MeterReading) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO meter_readings (register_id, read_on, value, note) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(register_id, read_on) DO UPDATE SET value = excluded.value, "
                "note = excluded.note",
                (reading.register_id, reading.read_on.isoformat(), float(reading.value), reading.note),
            )

    def save_reading_set(self, when: date, values: dict[int, float | None], note: str | None,
                         old_date: date | None = None) -> None:
        """Salvează toate cifrele citite într-o zi. old_date = ziua corectată (se poate muta pe `when`).
        O valoare None șterge cifra respectivă doar când corectezi."""
        new = when.isoformat()
        with self.conn:
            if old_date is not None:
                old = old_date.isoformat()
                for reg_id in values:
                    self.conn.execute("DELETE FROM meter_readings WHERE register_id = ? AND read_on = ?",
                                      (reg_id, old))
                if old != new:      # cifrele ascunse din aceeași zi se mută și ele
                    self.conn.execute("UPDATE OR IGNORE meter_readings SET read_on = ? WHERE read_on = ?",
                                      (new, old))
            for reg_id, value in values.items():
                if value is not None:
                    self.conn.execute(
                        "INSERT INTO meter_readings (register_id, read_on, value, note) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(register_id, read_on) DO UPDATE SET value = excluded.value, "
                        "note = excluded.note", (reg_id, new, float(value), note))

    def move_readings(self, ids: list[int], register_id: int, note_mark: str, undo: bool = False) -> None:
        """Mută citirile la alt registru, toate sau niciuna; nota arată că au fost mutate."""
        with self.conn:
            for rid in ids:
                note = (self.conn.execute("SELECT note FROM meter_readings WHERE id = ?", (rid,)).fetchone()[0] or "")
                note = note.replace(note_mark, "").strip()
                if not undo:
                    note = f"{note} {note_mark}".strip()
                self.conn.execute("UPDATE meter_readings SET register_id = ?, note = ? WHERE id = ?",
                                  (register_id, note or None, rid))

    def delete_readings_on(self, day: date) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM meter_readings WHERE read_on = ?", (day.isoformat(),))

    def delete_reading(self, reading_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM meter_readings WHERE id = ?", (reading_id,))

    def readings(self, register_id: int | None = None) -> list[MeterReading]:
        sql = "SELECT * FROM meter_readings"
        args: tuple = ()
        if register_id is not None:
            sql += " WHERE register_id = ?"
            args = (register_id,)
        sql += " ORDER BY read_on, register_id"
        return [
            MeterReading(r["register_id"], _d(r["read_on"]), r["value"], r["note"], r["id"])
            for r in self.conn.execute(sql, args)
        ]

    def last_reading(self, register_id: int) -> MeterReading | None:
        r = self.conn.execute(
            "SELECT * FROM meter_readings WHERE register_id = ? ORDER BY read_on DESC LIMIT 1",
            (register_id,),
        ).fetchone()
        return MeterReading(r["register_id"], _d(r["read_on"]), r["value"], r["note"], r["id"]) if r else None

    # --- facturi --------------------------------------------------------
    def save_invoice(self, inv: Invoice) -> None:
        inv.normalize()
        cols = Invoice.column_names()
        placeholders = ", ".join("?" for _ in cols)
        updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "month")
        with self.conn:
            self.conn.execute(
                f"INSERT INTO invoices ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT(month) DO UPDATE SET {updates}",
                tuple(getattr(inv, c) for c in cols),
            )
            self.conn.execute("DELETE FROM invoice_lines WHERE month = ?", (inv.month,))
            for pos, ln in enumerate(inv.lines):
                self.conn.execute(
                    "INSERT INTO invoice_lines (month, pos, period, index_start, index_end, price) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (inv.month, pos, ln.period, ln.index_start, ln.index_end, ln.price),
                )

    def delete_invoice(self, month: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM invoice_lines WHERE month = ?", (month,))
            self.conn.execute("DELETE FROM invoices WHERE month = ?", (month,))

    def invoices(self) -> list[Invoice]:
        cols = Invoice.column_names()
        rows = self.conn.execute(f"SELECT {', '.join(cols)} FROM invoices ORDER BY month").fetchall()
        invoices = [Invoice(**{c: r[c] for c in cols}) for r in rows]
        by_month = {i.month: i for i in invoices}
        for r in self.conn.execute("SELECT * FROM invoice_lines ORDER BY month, pos"):
            if r["month"] in by_month:
                by_month[r["month"]].lines.append(
                    InvoiceLine(r["index_start"], r["index_end"], r["price"], r["period"]))
        return invoices

    def invoice(self, month: str) -> Invoice | None:
        return next((i for i in self.invoices() if i.month == month), None)

    # --- ani cu date ------------------------------------------------------
    def years_with_data(self) -> list[int]:
        rows = self.conn.execute(
            "SELECT DISTINCT substr(day, 1, 4) AS y FROM daily_production "
            "UNION SELECT DISTINCT substr(month, 1, 4) FROM invoices "
            "UNION SELECT DISTINCT substr(read_on, 1, 4) FROM meter_readings ORDER BY 1"
        ).fetchall()
        return [int(r[0]) for r in rows if r[0]]
