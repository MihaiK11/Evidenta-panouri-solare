from datetime import date

import pytest

from solar_evidenta.core.running import describe_difference, running_month
from solar_evidenta.models import Invoice, InvoiceLine, MeterReading, MeterRegister

REGS = [MeterRegister(1, "import", "Consum", "import"),
        MeterRegister(2, "export", "Injectat", "export"),
        MeterRegister(3, "inverter", "Invertor", "production")]
NOV = Invoice("2026-11", lines=[InvoiceLine(9007, 9268, 3.95), InvoiceLine(9268, 9308, 4.99)],
              injected_kwh=245, sell_price=4.5)
NOV.normalize()


def test_consumption_starts_from_last_invoice_when_no_reading_at_month_start():
    readings = [MeterReading(1, date(2026, 12, 23), 9760.718),
                MeterReading(2, date(2026, 12, 23), 24907.782)]
    rm = running_month(REGS, readings, [NOV], {}, today=date(2026, 12, 23))
    assert rm.consumed.kwh == pytest.approx(452.718)
    assert rm.consumed.start_source != "citire"
    assert rm.injected is None                      # o singură citire 2.8.0
    assert rm.buy_price == 4.99                     # tariful cel nou, nu media
    assert rm.est_cost_lei == pytest.approx(452.718 / 22 * 31 * 4.99)
    assert any("2.8.0" in n for n in rm.notes)


def test_full_month_with_readings_and_self_consumption():
    readings = [MeterReading(1, date(2027, 1, 1), 9800), MeterReading(1, date(2027, 1, 11), 9900),
                MeterReading(2, date(2027, 1, 1), 25000), MeterReading(2, date(2027, 1, 11), 25030),
                MeterReading(3, date(2027, 1, 1), 27100), MeterReading(3, date(2027, 1, 11), 27150)]
    rm = running_month(REGS, readings, [NOV], {}, today=date(2027, 1, 12))
    assert rm.consumed.kwh == 100 and rm.injected.kwh == 30 and rm.produced.kwh == 50
    assert rm.self_consumed_kwh == 20
    assert rm.est_cost_lei == pytest.approx(10 * 31 * 4.99)
    assert rm.est_income_lei == pytest.approx(3 * 31 * 4.5)
    assert rm.est_saving_lei == pytest.approx(2 * 31 * 4.99)
    assert rm.est_gain_lei == pytest.approx(rm.est_income_lei + rm.est_saving_lei - rm.est_cost_lei)


def test_daily_sum_used_when_inverter_dates_differ():
    readings = [MeterReading(2, date(2027, 1, 1), 25000), MeterReading(2, date(2027, 1, 11), 25030)]
    prod = {date(2027, 1, d): 4.0 for d in range(1, 12)}
    rm = running_month(REGS, readings, [NOV], prod, today=date(2027, 1, 12))
    assert rm.produced is None
    assert rm.produced_days_kwh == 40.0          # 2..11 ianuarie
    assert rm.self_consumed_kwh == 10.0


def test_describe_difference():
    txt = describe_difference({"Contor": 452.7, "Aplicație": 450.0})
    assert "2.7 kWh" in txt and "0.6%" in txt
