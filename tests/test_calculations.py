from datetime import date

import pytest

from solar_evidenta.core.calculations import Tolerance, meter_delta, summarize
from solar_evidenta.models import Invoice, MeterReading, MeterRegister

REGS = [MeterRegister(1, "import", "Consum", "import"), MeterRegister(2, "export", "Injectat", "export")]


def _production(year, month, days, kwh):
    return {date(year, month, d): kwh for d in range(1, days + 1)}


def test_month_like_excel_january_2026():
    # valorile din foaia „2026”, ianuarie
    inv = Invoice("2026-01", index_start=5914, index_end=6832, buy_price=4.0,
                  injected_kwh=96, sell_price=2.62, injected_lei=251.52)
    prod = {date(2026, 1, 1): 149.73}
    [s] = summarize(["2026-01"], prod, [], [], [inv], opening_balance=7804.33,
                    opening_month="2026-01", today=date(2026, 1, 15))
    assert s.consumed_kwh == 918
    assert s.cost_lei == pytest.approx(3672)
    assert s.self_consumed_kwh == pytest.approx(53.73)
    assert s.self_consumed_value_lei == pytest.approx(214.92)
    assert s.balance_lei == pytest.approx(4383.85)  # = O6 din Excel


def test_balance_is_cumulative_and_starts_at_opening_month():
    invs = [
        Invoice("2026-01", 0, 100, buy_price=2, injected_kwh=10, sell_price=1),
        Invoice("2026-02", 100, 150, buy_price=2, injected_kwh=20, sell_price=1, compensation_lei=5),
    ]
    out = summarize(["2026-01", "2026-02"], {}, [], [], invs, opening_balance=1000,
                    opening_month="2026-01", today=date(2026, 3, 1))
    assert out[0].balance_lei == pytest.approx(1000 + 10 - 200)
    assert out[1].balance_lei == pytest.approx(810 + 20 + 5 - 100)


def test_retained_counts_as_injected():
    inv = Invoice("2025-05", 0, 10, buy_price=1, injected_kwh=787, retained_kwh=115)
    [s] = summarize(["2025-05"], {date(2025, 5, 1): 1000.0}, [], [], [inv], today=date(2025, 5, 2))
    assert s.injected_kwh == 902
    assert s.self_consumed_kwh == pytest.approx(98)


def test_meter_delta_uses_reading_on_first_of_next_month():
    readings = [MeterReading(1, date(2026, 10, 1), 8810), MeterReading(1, date(2026, 11, 1), 9007)]
    assert meter_delta(readings, "2026-10") == 197
    assert meter_delta(readings, "2026-11") is None


def test_checks_flag_invoice_vs_meter_and_wrong_amount():
    inv = Invoice("2026-10", 8813, 9007, buy_price=3.95, injected_kwh=390, sell_price=4.06,
                  injected_lei=2388.72)
    readings = [MeterReading(1, date(2026, 10, 1), 8700), MeterReading(1, date(2026, 11, 1), 9000)]
    [s] = summarize(["2026-10"], _production(2026, 10, 31, 15), REGS, readings, [inv],
                    tolerance=Tolerance(), today=date(2026, 12, 1))
    text = " | ".join(s.checks)
    assert "Consum factură" in text          # 194 vs 300 de la contor
    assert "Suma pt. injectare" in text      # 2388.72 ≠ 390 × 4.06


def test_checks_index_continuity_and_missing_days():
    invs = [Invoice("2026-01", 0, 100, buy_price=1), Invoice("2026-02", 105, 200, buy_price=1)]
    out = summarize(["2026-02"], _production(2026, 2, 20, 5), [], [], invs, today=date(2026, 4, 1))
    text = " | ".join(out[0].checks)
    assert "nu continuă" in text
    assert "Lipsesc date de producție pentru 8 zile" in text


def test_no_invoice_falls_back_to_meter():
    readings = [MeterReading(1, date(2026, 3, 1), 100), MeterReading(1, date(2026, 4, 1), 180),
                MeterReading(2, date(2026, 3, 1), 50), MeterReading(2, date(2026, 4, 1), 250)]
    [s] = summarize(["2026-03"], _production(2026, 3, 31, 10), REGS, readings, [],
                    today=date(2026, 3, 20))
    assert s.consumed_kwh == 80
    assert s.injected_kwh == 200
    assert s.self_consumed_kwh == pytest.approx(110)


def test_gain_is_income_plus_saving_minus_cost():
    inv = Invoice("2026-07", 0, 112, buy_price=3.95, injected_kwh=1140, sell_price=2.62,
                  injected_lei=2986.8, compensation_lei=10)
    [s] = summarize(["2026-07"], {date(2026, 7, 1): 1418.12}, [], [], [inv], today=date(2026, 8, 2))
    assert s.cost_lei == pytest.approx(442.4)
    assert s.self_consumed_value_lei == pytest.approx(278.12 * 3.95)
    assert s.cash_net_lei == pytest.approx(2986.8 + 10 - 442.4)
    assert s.gain_lei == pytest.approx(2986.8 + 10 + 278.12 * 3.95 - 442.4)


def test_production_falls_back_to_app_counter():
    regs = [MeterRegister(3, "production", "Aplicație", "production")]
    readings = [MeterReading(3, date(2024, 4, 1), 1000), MeterReading(3, date(2024, 5, 1), 1265)]
    [s] = summarize(["2024-04"], {}, regs, readings, [], today=date(2024, 5, 2))
    assert s.produced_kwh == 265
    assert s.produced_source == "contor aplicație"


def test_invoice_with_two_tariffs_like_november_2026(tmp_path):
    from solar_evidenta.db import Repository, connect
    from solar_evidenta.models import InvoiceLine
    inv = Invoice("2026-11", lines=[
        InvoiceLine(9007, 9268, 3.95, "31.10.2026–26.11.2026"),
        InvoiceLine(9268, 9308, 4.99, "27.11.2026–30.11.2026"),
    ])
    assert inv.consumed_kwh == 301
    assert inv.cost_lei == pytest.approx(1230.55)
    repo = Repository(connect(tmp_path / "t.db"))
    repo.save_invoice(inv)
    back = repo.invoice("2026-11")
    assert (back.index_start, back.index_end) == (9007, 9308)
    assert back.buy_price == pytest.approx(1230.55 / 301, abs=1e-4)
    assert len(back.lines) == 2 and back.lines[1].price == 4.99
    assert back.cost_lei == pytest.approx(1230.55)
    [s] = summarize(["2026-11"], {}, [], [], [back], today=date(2026, 12, 5))
    assert s.cost_lei == pytest.approx(1230.55)


def test_inverter_and_app_counters_are_separate_sources():
    regs = [MeterRegister(3, "production", "Aplicație", "production"),
            MeterRegister(4, "inverter", "Invertor", "production")]
    readings = [MeterReading(3, date(2026, 12, 1), 19000), MeterReading(3, date(2027, 1, 1), 19300),
                MeterReading(4, date(2026, 12, 1), 26800), MeterReading(4, date(2027, 1, 1), 27100)]
    [s] = summarize(["2026-12"], {}, regs, readings, [], today=date(2027, 1, 2))
    assert s.produced_kwh == 300 and s.produced_source == "contor invertor"   # nu 600 (nu se adună)
    assert s.sources["produced"] == {"Aplicație (contor total)": 300, "Invertor (Total)": 300}
    assert "produced" not in s.mismatches


def test_inverter_register_is_created_by_migration(tmp_path):
    from solar_evidenta.db import Repository, connect
    repo = Repository(connect(tmp_path / "t.db"))
    reg = repo.register_by_code("inverter")
    assert reg is not None and reg.kind == "production"
