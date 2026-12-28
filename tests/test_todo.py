from datetime import date, timedelta

from solar_evidenta.core.format import days_text, fmt, fmt_exact, signed
from solar_evidenta.core.todo import todo
from solar_evidenta.models import Invoice, MeterReading


def test_format():
    n = "\u00a0"
    assert fmt(1583.4) == f"1{n}583,40" and fmt(-12.5, 1) == "−12,5" and fmt(None) == "—"
    assert fmt(-0.001) == "0,00" and signed(0.0) == "+0,00" and signed(-3, 0) == "−3"
    assert fmt_exact(24907.782) == f"24{n}907,782" and fmt_exact(4.0) == "4" and fmt_exact(100) == "100"
    assert (days_text(1), days_text(12), days_text(25), days_text(101)) == ("1 zi", "12 zile", "25 de zile", "101 zile")


def _days(start, end, skip=()):
    return {start + timedelta(days=i) for i in range((end - start).days + 1)} - set(skip)


def test_everything_done():
    today = date(2026, 12, 28)
    invoices = [Invoice(m, injected_kwh=1) for m in ("2026-09", "2026-10", "2026-11")]
    assert todo(invoices, [MeterReading(1, date(2026, 12, 23), 1)], _days(date(2026, 9, 1), today), today) == []


def test_what_is_missing():
    today = date(2027, 1, 6)
    invoices = [Invoice("2026-09", injected_kwh=0), Invoice("2026-11")]
    got = todo(invoices, [MeterReading(1, date(2026, 12, 1), 1)],
               _days(date(2026, 9, 1), today, [date(2026, 12, 24), date(2026, 10, 1)]), today)
    assert [(t.page, t.month) for t in got] == [
        ("invoices", "2026-10"), ("invoices", "2026-11"), ("meter", None), ("production", None)]
    assert got[0].text == "2 facturi lipsă, prima pe octombrie 2026" and got[3].text == "Producția: lipsește 1 zi"


def test_recent_act_is_not_late_yet_and_empty_database():
    invoices = [Invoice("2026-11")]
    assert todo(invoices, [], set(), date(2026, 12, 10)) == []
    assert [t.month for t in todo(invoices, [], set(), date(2026, 12, 20))] == ["2026-11"]
    assert todo([], [], set(), date(2026, 12, 20)) == []
