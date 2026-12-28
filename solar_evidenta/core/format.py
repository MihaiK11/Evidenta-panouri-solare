"""Cum se scriu cifrele și datele peste tot în aplicație: 1 583,40 · −12,5 · „noiembrie 2026”."""
from __future__ import annotations

from ..config import MONTHS_RO

NBSP = "\u00a0"      # spațiu care nu se rupe la capăt de rând
WEEKDAYS = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]


def fmt(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "—"
    text = f"{abs(value):,.{decimals}f}".replace(",", NBSP).replace(".", ",")
    zero = not text.strip("0," + NBSP)
    return text if value >= 0 or zero else f"−{text}"


def signed(value: float, decimals: int = 2) -> str:
    """Mereu cu semn: +12,00 / −12,00."""
    return f"{'+' if value >= 0 else ''}{fmt(value, decimals)}"


def fmt_exact(value: float) -> str:
    """Toate zecimalele care contează, fără zerouri la coadă (indexuri, prețuri)."""
    text = f"{abs(value):,.5f}".rstrip("0").rstrip(".").replace(",", NBSP).replace(".", ",")
    return text if value >= 0 else f"−{text}"


def month_label(month: str) -> str:
    """„2026-11” -> „Noiembrie 2026”."""
    return f"{MONTHS_RO[int(month[5:7]) - 1]} {month[:4]}"


def days_text(n: int) -> str:
    if n == 1:
        return "1 zi"
    return f"{n} zile" if n % 100 < 20 and (n < 20 or n % 100 > 0) else f"{n} de zile"
