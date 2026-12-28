import pytest

from solar_evidenta.core.payback import add_months, payback
from solar_evidenta.models import MonthSummary


def _s(month, income, saving):
    return MonthSummary(month=month, income_lei=income, self_consumed_value_lei=saving)


def test_add_months():
    assert add_months("2026-11", 3) == "2027-02"
    assert add_months("2026-01", 0) == "2026-01"


def test_payback_counts_income_plus_savings_not_grid_cost():
    ss = [_s(f"2026-{m:02d}", 800, 200) for m in range(1, 13)]
    ss[0].cost_lei = 5000          # plata pe curent nu contează
    p = payback(ss, invested=30000, start_month="2026-01")
    assert p.recovered == 12000
    assert p.avg_month == 1000
    assert p.months_left == 19
    assert p.payback_month == "2028-07"
    assert p.percent == pytest.approx(40)


def test_months_without_data_and_done():
    ss = [_s("2026-01", 600, 0), _s("2026-03", 600, 0)]   # februarie lipsește
    p = payback(ss, invested=1000, start_month="2026-01")
    assert p.months_without_data == ["2026-02"]
    assert p.done_month == "2026-03" and p.months_left == 0 and p.remaining == 0


def test_cash_mode_is_income_minus_cost():
    ss = [MonthSummary(month=f"2026-{m:02d}", income_lei=800, self_consumed_value_lei=200, cost_lei=300,
                       cash_net_lei=500) for m in range(1, 13)]
    p = payback(ss, invested=12000, start_month="2026-01", mode="cash")
    assert p.recovered == 6000 and p.avg_month == 500 and p.months_left == 13


def test_cash_mode_negative_never_pays_back():
    ss = [MonthSummary(month="2026-01", cash_net_lei=1200), MonthSummary(month="2026-02", cash_net_lei=-1500)]
    p = payback(ss, invested=1000, start_month="2026-01", mode="cash")
    assert p.recovered == -300 and p.percent == 0
    assert p.done_month is None and p.payback_month is None


def test_projection_slows_down_and_prudent_case_is_longer():
    ss = [_s(f"2026-{m:02d}", 800, 200) for m in range(1, 13)]
    p = payback(ss, invested=132000, start_month="2026-01")             # mai sunt 120 000 lei
    assert 120 < p.months_left < 126                                    # fără degradare ar fi exact 120
    assert p.projection[-1][0] == p.payback_month and p.projection[-1][1] >= 132000
    assert p.prudent_months > p.months_left * 1.5                       # 800 × 0,53 + 200 = 624 lei pe lună
    assert _s("2026-01", 800, 200).benefit_lei == 1000
