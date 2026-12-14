"""Shared fake companies so the tests never touch the internet."""

import pytest

from comps_dcf.data import CompanyData

M = 1e6


def make_company(ticker="TGT", price=20.0, shares=100 * M, debt=500 * M, cash=100 * M,
                 revenue=1000 * M, ebitda=200 * M, net_income=80 * M, **kw) -> CompanyData:
    history = kw.pop("history", {
        "years": ["2023", "2024", "2025"],
        "revenue": [900 * M, 950 * M, 1000 * M],
        "ebitda": [180 * M, 190 * M, 200 * M],
        "da": [40 * M, 42 * M, 45 * M],
        "capex": [50 * M, 50 * M, 50 * M],
        "nwc": [0, 0, 0],
        "tax_rate": [0.21, 0.21, 0.21],
        "interest_expense": [30 * M],
    })
    return CompanyData(ticker=ticker, name=f"{ticker} Inc", price=price, shares=shares, total_debt=debt,
                       cash=cash, revenue=revenue, ebitda=ebitda, net_income=net_income, beta=1.0,
                       week52_low=price * 0.8, week52_high=price * 1.2, history=history, **kw)


@pytest.fixture
def target():
    return make_company()


@pytest.fixture
def peers():
    # EV/EBITDA multiples: 8x, 10x, 12x (EV = price*shares + debt - cash)
    return [
        make_company("P1", price=10.0, shares=100 * M, debt=600 * M, cash=0, ebitda=200 * M),   # EV 1600 -> 8x
        make_company("P2", price=15.0, shares=100 * M, debt=500 * M, cash=0, ebitda=200 * M),   # EV 2000 -> 10x
        make_company("P3", price=20.0, shares=100 * M, debt=400 * M, cash=0, ebitda=200 * M),   # EV 2400 -> 12x
    ]
