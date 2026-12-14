"""Discounted cash flow (DCF) valuation.

Idea: a business is worth the present value of the cash it will generate.
We project 5 years of unlevered free cash flow (cash available to ALL capital
providers, before interest), add a terminal value for everything after year 5,
and discount it all back at the WACC.

The Excel workbook rebuilds this exact logic as live formulas. This Python
version exists so the console summary, the web app and the tests can use the
same numbers without opening Excel.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from comps_dcf import config
from comps_dcf.data import CompanyData


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _avg(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


@dataclass
class DCFAssumptions:
    # Starting point
    base_revenue: float            # Last fiscal-year revenue
    # Operating assumptions (base case, one per projection year)
    revenue_growth: list[float]
    ebitda_margin: list[float]
    da_pct_revenue: float          # D&A as % of revenue
    capex_pct_revenue: list[float] # Capital expenditures as % of revenue, one per year
    nwc_pct_revenue: float         # Net working capital as % of revenue
    tax_rate: float
    # Cost of capital (WACC) inputs
    risk_free_rate: float
    beta: float
    equity_risk_premium: float
    pre_tax_cost_of_debt: float
    # Terminal value
    terminal_growth: float
    exit_multiple: float           # EV / EBITDA applied to year-5 EBITDA
    # Balance sheet / market data for the equity bridge
    market_cap: float
    total_debt: float
    cash: float
    shares: float
    current_price: float
    scenario: str = "base"

    def scenario_adjusted(self) -> tuple[list[float], list[float]]:
        """Growth and margin after applying the bear/base/bull adjustment."""
        adj = config.SCENARIOS[self.scenario]
        growth = [g + adj["growth"] for g in self.revenue_growth]
        margin = [m + adj["margin"] for m in self.ebitda_margin]
        return growth, margin


def industry_beta(betas: list[float | None]) -> float:
    """Blume-adjusted median beta of the target and its peers.

    A single stock's regression beta is noisy (Yahoo shows 0.27 for Wendy's).
    The median across similar companies is more stable, and the Blume adjustment
    pulls it toward 1.0 because measured betas tend to drift that way over time.
    """
    vals = sorted(b for b in betas if b is not None and b > 0)
    if not vals:
        return config.DEFAULT_BETA
    mid = len(vals) // 2
    median = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    return config.BLUME_WEIGHT * median + (1 - config.BLUME_WEIGHT) * 1.0


def default_assumptions(c: CompanyData, exit_multiple: float | None, scenario: str = "base",
                        peer_betas: list[float | None] | None = None) -> DCFAssumptions:
    """Build sensible starting assumptions from the company's own history.

    These are a starting point, not a forecast: the whole point of the Excel
    input section is that you override them with your own view.
    """
    h = c.history
    revs = [r for r in h.get("revenue", []) if r]  # oldest -> newest

    # Revenue growth: start at the historical CAGR (capped to a sane range) and
    # fade linearly toward a long-run rate by year 5. Fast growth rarely lasts.
    if len(revs) >= 2 and revs[0] > 0:
        cagr = (revs[-1] / revs[0]) ** (1 / (len(revs) - 1)) - 1
    else:
        cagr = config.LONG_RUN_REVENUE_GROWTH
    start = _clip(cagr, -0.05, 0.20)
    end = config.LONG_RUN_REVENUE_GROWTH
    n = config.PROJECTION_YEARS
    growth = [start + (end - start) * i / (n - 1) for i in range(n)]

    def pct_of_rev(key: str, fallback: float, lo: float, hi: float) -> float:
        ratios = [v / r for v, r in zip(h.get(key, []), h.get("revenue", [])) if v is not None and r]
        return _clip(_avg(ratios) if ratios else fallback, lo, hi)

    # Margin: hold today's (LTM) EBITDA margin flat. Using an older multi-year average
    # would overstate profits for a company whose margins are shrinking.
    if c.ebitda is not None and c.revenue:
        margin = _clip(c.ebitda / c.revenue, -0.2, 0.7)
    else:
        margin = pct_of_rev("ebitda", 0.15, -0.2, 0.7)
    da_pct = pct_of_rev("da", 0.04, 0.0, 0.25)
    # Capex: start at the historical level and fade to D&A by year 5. A fast-growing
    # company spends heavily on growth (new stores/clubs); once growth slows to a
    # steady state, it only needs to replace what wears out, roughly equal to D&A.
    capex_start = pct_of_rev("capex", 0.04, 0.0, 0.40)
    capex_pct = [capex_start + (da_pct - capex_start) * i / (n - 1) for i in range(n)]
    nwc_pct = pct_of_rev("nwc", 0.0, -0.15, 0.25)
    tax = _clip(_avg(h.get("tax_rate", [])) or config.DEFAULT_TAX_RATE, 0.10, 0.30)

    # Cost of debt = interest expense / debt, but never below what new borrowing
    # would cost today (risk-free + a minimum credit spread).
    interest = _avg(h.get("interest_expense", [])[-1:])
    kd = interest / c.total_debt if interest and c.total_debt else config.DEFAULT_COST_OF_DEBT
    kd = _clip(kd, config.RISK_FREE_RATE + config.MIN_DEBT_SPREAD, 0.12)

    beta = industry_beta([c.beta] + list(peer_betas or [])) if peer_betas is not None else (
        c.beta if c.beta else config.DEFAULT_BETA)

    return DCFAssumptions(
        # Start from LTM revenue: the most recent full year of actual results
        base_revenue=c.revenue if c.revenue else revs[-1],
        revenue_growth=growth,
        ebitda_margin=[margin] * n,
        da_pct_revenue=da_pct,
        capex_pct_revenue=capex_pct,
        nwc_pct_revenue=nwc_pct,
        tax_rate=tax,
        risk_free_rate=config.RISK_FREE_RATE,
        beta=_clip(beta, 0.3, 2.5),
        equity_risk_premium=config.EQUITY_RISK_PREMIUM,
        pre_tax_cost_of_debt=kd,
        terminal_growth=config.TERMINAL_GROWTH,
        exit_multiple=exit_multiple if exit_multiple else 10.0,
        market_cap=c.market_cap,
        total_debt=c.total_debt,
        cash=c.cash,
        shares=c.shares,
        current_price=c.price,
        scenario=scenario,
    )


def wacc(a: DCFAssumptions) -> float:
    """Weighted average cost of capital, using market-value weights.

    Cost of equity (CAPM) = risk-free + beta * equity risk premium
    After-tax cost of debt = pre-tax cost * (1 - tax), since interest is tax deductible
    """
    cost_of_equity = a.risk_free_rate + a.beta * a.equity_risk_premium
    after_tax_kd = a.pre_tax_cost_of_debt * (1 - a.tax_rate)
    total = a.market_cap + a.total_debt
    return (a.market_cap / total) * cost_of_equity + (a.total_debt / total) * after_tax_kd


def project(a: DCFAssumptions) -> list[dict[str, float]]:
    """Five-year projection of unlevered free cash flow (UFCF).

    UFCF = EBIT * (1 - tax) + D&A - capex - increase in NWC
    """
    growth, margin = a.scenario_adjusted()
    rows, prev_rev = [], a.base_revenue
    for g, m, capex_pct in zip(growth, margin, a.capex_pct_revenue):
        rev = prev_rev * (1 + g)
        ebitda = rev * m
        da = rev * a.da_pct_revenue
        ebit = ebitda - da
        taxes = max(ebit, 0) * a.tax_rate          # no tax on losses (simplification)
        capex = rev * capex_pct
        delta_nwc = a.nwc_pct_revenue * (rev - prev_rev)  # growth ties up working capital
        ufcf = ebit - taxes + da - capex - delta_nwc
        rows.append(dict(revenue=rev, growth=g, ebitda=ebitda, margin=m, da=da, ebit=ebit,
                         taxes=taxes, capex=capex, delta_nwc=delta_nwc, ufcf=ufcf))
        prev_rev = rev
    return rows


def _price_from_tv(a: DCFAssumptions, rows, r: float, terminal_value: float) -> float:
    """Discount the UFCFs and the terminal value, then bridge EV -> price per share."""
    pv_fcf = sum(row["ufcf"] / (1 + r) ** (t + 1) for t, row in enumerate(rows))
    pv_tv = terminal_value / (1 + r) ** len(rows)
    enterprise_value = pv_fcf + pv_tv
    equity_value = enterprise_value - a.total_debt + a.cash
    return equity_value / a.shares


def price_perpetuity(a: DCFAssumptions, r: float | None = None, g: float | None = None) -> float:
    """Gordon growth: TV = UFCF_5 * (1 + g) / (WACC - g)."""
    r = wacc(a) if r is None else r
    g = a.terminal_growth if g is None else g
    rows = project(a)
    tv = rows[-1]["ufcf"] * (1 + g) / (r - g)
    return _price_from_tv(a, rows, r, tv)


def price_exit_multiple(a: DCFAssumptions, r: float | None = None, multiple: float | None = None) -> float:
    """Exit multiple: TV = EBITDA_5 * EV/EBITDA multiple (what a buyer might pay in year 5)."""
    r = wacc(a) if r is None else r
    multiple = a.exit_multiple if multiple is None else multiple
    rows = project(a)
    tv = rows[-1]["ebitda"] * multiple
    return _price_from_tv(a, rows, r, tv)


@dataclass
class SensitivityGrid:
    row_label: str
    col_label: str
    rows: list[float]
    cols: list[float]
    values: list[list[float]] = field(default_factory=list)


def wacc_axis(a: DCFAssumptions, step: float = 0.01) -> list[float]:
    w = wacc(a)  # centre on the exact base-case WACC so the middle cell = base-case price
    return [w + step * i for i in range(-2, 3)]


def sensitivity_growth(a: DCFAssumptions) -> SensitivityGrid:
    waccs = wacc_axis(a)
    gs = [a.terminal_growth + 0.005 * i for i in range(-2, 3)]
    grid = SensitivityGrid("WACC", "Terminal growth", waccs, gs)
    grid.values = [[price_perpetuity(a, r=w, g=g) for g in gs] for w in waccs]
    return grid


def sensitivity_multiple(a: DCFAssumptions) -> SensitivityGrid:
    waccs = wacc_axis(a)
    ms = [a.exit_multiple + i for i in range(-2, 3)]
    grid = SensitivityGrid("WACC", "Exit EV/EBITDA", waccs, ms)
    grid.values = [[price_exit_multiple(a, r=w, multiple=m) for m in ms] for w in waccs]
    return grid
