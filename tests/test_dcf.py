import pytest

from comps_dcf import dcf


@pytest.fixture
def a(target):
    return dcf.default_assumptions(target, exit_multiple=10.0)


def test_wacc_hand_calculation(a):
    a.beta, a.risk_free_rate, a.equity_risk_premium = 1.0, 0.04, 0.06   # cost of equity 10%
    a.pre_tax_cost_of_debt, a.tax_rate = 0.05, 0.20                     # after-tax 4%
    a.market_cap, a.total_debt = 750.0, 250.0                            # 75% / 25%
    assert dcf.wacc(a) == pytest.approx(0.75 * 0.10 + 0.25 * 0.04)


def test_projection_ufcf_formula(a):
    row = dcf.project(a)[0]
    ebit = row["ebitda"] - row["da"]
    expected = ebit * (1 - a.tax_rate) + row["da"] - row["capex"] - row["delta_nwc"]
    assert row["ufcf"] == pytest.approx(expected)


def test_growth_fades_to_long_run(a):
    assert a.revenue_growth[-1] == pytest.approx(0.03)
    assert len(a.revenue_growth) == 5


def test_higher_wacc_means_lower_price(a):
    w = dcf.wacc(a)
    assert dcf.price_perpetuity(a, r=w + 0.01) < dcf.price_perpetuity(a, r=w)


def test_sensitivity_centre_equals_base_case(a):
    grid = dcf.sensitivity_growth(a)
    assert grid.values[2][2] == pytest.approx(dcf.price_perpetuity(a))
