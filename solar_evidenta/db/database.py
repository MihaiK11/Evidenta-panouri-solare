"""Conexiune SQLite + migrări simple, numerotate.

Ca să schimbi structura bazei de date: adaugă un element NOU la finalul
listei MIGRATIONS (nu modifica cele existente). La pornire, aplicația rulează
automat migrările care lipsesc.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

MIGRATIONS: list[str] = [
    # 1 — schema inițială
    """
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT
    );

    -- Producția zilnică a panourilor (din Solarman, import sau introdusă manual)
    CREATE TABLE daily_production (
        day        TEXT PRIMARY KEY,              -- YYYY-MM-DD
        kwh        REAL NOT NULL,
        source     TEXT NOT NULL DEFAULT 'manual', -- solarman | manual | excel | csv
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    -- Registrele contorului (se pot adăuga oricând din aplicație)
    CREATE TABLE meter_registers (
        id     INTEGER PRIMARY KEY,
        code   TEXT NOT NULL UNIQUE,
        name   TEXT NOT NULL,
        kind   TEXT NOT NULL CHECK (kind IN ('import', 'export', 'production', 'other')),
        active INTEGER NOT NULL DEFAULT 1,
        sort   INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE meter_readings (
        id          INTEGER PRIMARY KEY,
        register_id INTEGER NOT NULL REFERENCES meter_registers(id) ON DELETE CASCADE,
        read_on     TEXT NOT NULL,                -- YYYY-MM-DD
        value       REAL NOT NULL,
        note        TEXT,
        UNIQUE (register_id, read_on)
    );

    -- O factură / chitanță pe lună de la furnizor
    CREATE TABLE invoices (
        month            TEXT PRIMARY KEY,        -- YYYY-MM
        index_start      REAL,                    -- index consum început (pe factură)
        index_end        REAL,                    -- index consum sfârșit
        buy_price        REAL,                    -- lei/kWh plătiți pentru consum
        injected_kwh     REAL,                    -- kWh injectați achitați de furnizor
        sell_price       REAL,                    -- lei/kWh primiți pentru injectare
        injected_lei     REAL,                    -- lei primiți (dacă e gol: kWh × preț)
        retained_kwh     REAL,                    -- kWh reținuți de furnizor
        retained_lei     REAL,
        compensation_lei REAL,                    -- compensație de la stat
        adjustment_lei   REAL,                    -- alte corecții ale soldului
        note             TEXT
    );

    INSERT INTO meter_registers (code, name, kind, sort) VALUES
        ('import',     'Consum din rețea (1.8.0)',  'import',     1),
        ('export',     'Injectat în rețea (2.8.0)', 'export',     2),
        ('production', 'Contor producție panouri',  'production', 3);
    """,
    # 2 — registrul de producție = contorul total din aplicația Solarman
    """
    UPDATE meter_registers SET name = 'Producție totală (aplicație)'
     WHERE code = 'production' AND name = 'Contor producție panouri';
    """,
    # 3 — rânduri de consum cu tarife diferite pe aceeași factură
    """
    CREATE TABLE invoice_lines (
        id          INTEGER PRIMARY KEY,
        month       TEXT NOT NULL REFERENCES invoices(month) ON DELETE CASCADE,
        pos         INTEGER NOT NULL,
        period      TEXT,
        index_start REAL,
        index_end   REAL,
        price       REAL,
        UNIQUE (month, pos)
    );
    """,
    # 4 — contorul de producție de pe ecranul invertorului („Total: … kWh”)
    """
    UPDATE meter_registers SET code = 'inverter', kind = 'production'
     WHERE code = 'total_invertor'
       AND NOT EXISTS (SELECT 1 FROM meter_registers WHERE code = 'inverter');
    INSERT OR IGNORE INTO meter_registers (code, name, kind, sort)
        VALUES ('inverter', 'Total invertor (ecranul invertorului)', 'production', 4);
    """,
]


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version, script in enumerate(MIGRATIONS, start=1):
        if version > current:
            with conn:
                conn.executescript(script)
                conn.execute(f"PRAGMA user_version = {version}")
