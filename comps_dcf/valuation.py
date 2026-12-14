"""Glue code: fetch data, run comps + DCF, collect sanity-check warnings.

Both the command-line tool (main.py) and anything else that needs a full
valuation call run_valuation(), so the logic lives in exactly one place.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from comps_dcf import comps, dcf
from comps_dcf.data import CompanyData, get_company, get_peers

log = logging.getLogger(__name__)


@dataclass
class ValuationResult:
    target: CompanyData
    peers: list[CompanyData]
    skipped: list[str]
    stats: dict
    implied: dict
    assumptions: dcf.DCFAssumptions
    projection: list[dict]
    wacc: float
    price_perpetuity: float
    price_exit: float
    sens_growth: dcf.SensitivityGrid
    sens_multiple: dcf.SensitivityGrid
    warnings: list[str] = field(default_factory=list)


def football_field(r: ValuationResult) -> list[tuple[str, float, float]]:
    """(method, low, high) price ranges, matching the Excel Football Field sheet.

    Comps: 25th-75th percentile peer multiples. DCF: min/max of the inner 3x3 of
    each sensitivity grid (WACC +/- 1 step, growth or multiple +/- 1 step).
    Methods with a negative or missing result are left out.
    """
    rows = []
    t = r.target
    if t.week52_low and t.week52_high:
        rows.append(("52-week trading range", t.week52_low, t.week52_high))
    for name, imp in r.implied.items():
        rows.append((f"Comps: {name}", imp["low"], imp["high"]))
    for label, grid in [("DCF: perpetuity growth", r.sens_growth), ("DCF: exit multiple", r.sens_multiple)]:
        inner = [v for row in grid.values[1:4] for v in row[1:4]]
        rows.append((label, min(inner), max(inner)))
    return [(m, lo, hi) for m, lo, hi in rows if lo is not None and hi is not None and lo > 0 and hi > 0]


def sanity_checks(r: ValuationResult) -> list[str]:
    """Flag results that deserve a second look before anyone relies on them."""
    w = []
    a, t = r.assumptions, r.target
    if len(r.peers) < 3:
        w.append(f"Only {len(r.peers)} usable peers: comps statistics are thin.")
    if t.ebitda is not None and t.ebitda <= 0:
        w.append("Target EBITDA is negative: EV/EBITDA and the exit-multiple DCF are not meaningful.")
    if t.net_income is not None and t.net_income <= 0:
        w.append("Target net income is negative: P/E is not meaningful.")
    if a.market_cap and a.total_debt / (a.market_cap + a.total_debt) > 0.5:
        w.append("Debt is over half of total capital: equity value is very sensitive to EV "
                 "(small EV changes swing the share price a lot).")
    if r.projection[-1]["ufcf"] <= 0:
        w.append("Year-5 free cash flow is negative, so the perpetuity-growth value is not meaningful. "
                 "Check the capex and margin assumptions, or rely on the exit-multiple method.")
    tv_share = _tv_share_of_ev(r)
    if tv_share is not None and tv_share > 0.8:
        w.append(f"Terminal value is {tv_share:.0%} of DCF enterprise value: the answer depends mostly on "
                 "long-run assumptions.")
    if r.wacc - a.terminal_growth < 0.03:
        w.append("WACC is within 3 points of terminal growth: the perpetuity value is very sensitive.")
    p, e = r.price_perpetuity, r.price_exit
    if min(p, e) > 0 and max(p, e) / min(p, e) > 1.5:
        w.append(f"The two DCF methods disagree by more than 50% (${p:,.2f} vs ${e:,.2f}): the exit multiple "
                 "and the perpetuity growth rate imply different futures.")
    own = comps.compute_multiples(t)["EV/EBITDA"]
    if own and a.exit_multiple and abs(a.exit_multiple / own - 1) > 0.3:
        w.append(f"Exit multiple ({a.exit_multiple:.1f}x peer median) is far from {t.ticker}'s own current "
                 f"EV/EBITDA ({own:.1f}x): the market prices {t.ticker} differently from its peers.")
    if r.wacc < 0.06:
        w.append(f"WACC of {r.wacc:.1%} is low (cheap debt and/or low beta); a small change moves the value a lot.")
    rev = r.stats["EV/Revenue"]
    if rev["p25"] and rev["p75"] and rev["p75"] / rev["p25"] > 2:
        w.append("Peer EV/Revenue multiples vary more than 2x: margins or business models (e.g. franchised vs "
                 "company-operated) differ, so EV/Revenue is the least reliable comps method here.")
    if t.history.get("revenue") and len([x for x in t.history["revenue"] if x]) < 3:
        w.append("Fewer than 3 years of history: default assumptions are less reliable.")
    return w


def _tv_share_of_ev(r: ValuationResult) -> float | None:
    """Share of perpetuity-method EV that comes from the terminal value (None if not meaningful)."""
    rows, wacc, g = r.projection, r.wacc, r.assumptions.terminal_growth
    pv_fcf = sum(row["ufcf"] / (1 + wacc) ** (i + 1) for i, row in enumerate(rows))
    pv_tv = rows[-1]["ufcf"] * (1 + g) / (wacc - g) / (1 + wacc) ** len(rows)
    total = pv_fcf + pv_tv
    return pv_tv / total if total > 0 and pv_tv > 0 else None


def run_valuation(ticker: str, peer_tickers: list[str], refresh: bool = False,
                  scenario: str = "base") -> ValuationResult:
    """Full pipeline for one target. Raises MissingDataError if the TARGET lacks data."""
    target = get_company(ticker, refresh=refresh)
    peer_tickers = [p for p in peer_tickers if p.upper() != ticker.upper()]
    peers = get_peers(peer_tickers, refresh=refresh)
    used = {p.ticker for p in peers}
    skipped = [p.upper() for p in peer_tickers if p.upper() not in used]
    if not peers:
        log.warning("No usable peers: comps will be empty and the exit multiple falls back to 10.0x")

    stats = comps.peer_stats(peers)
    implied = comps.implied_price_ranges(target, stats)
    a = dcf.default_assumptions(target, stats["EV/EBITDA"]["median"], scenario=scenario,
                                peer_betas=[p.beta for p in peers])

    result = ValuationResult(
        target=target, peers=peers, skipped=skipped, stats=stats, implied=implied, assumptions=a,
        projection=dcf.project(a), wacc=dcf.wacc(a),
        price_perpetuity=dcf.price_perpetuity(a), price_exit=dcf.price_exit_multiple(a),
        sens_growth=dcf.sensitivity_growth(a), sens_multiple=dcf.sensitivity_multiple(a),
    )
    if skipped:
        result.warnings.append(f"Skipped peers with missing data: {', '.join(skipped)}")
    result.warnings += sanity_checks(result)
    return result
