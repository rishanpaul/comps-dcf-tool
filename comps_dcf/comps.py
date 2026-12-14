"""Comparable company analysis ("comps").

Idea: similar businesses should trade at similar valuation multiples. We measure
how the market prices the peers (e.g. EV / EBITDA), then apply those multiples
to the target's own numbers to get an implied value for the target.
"""

from __future__ import annotations

import statistics

from comps_dcf.data import CompanyData

# Each multiple: (display name, numerator, denominator attribute on CompanyData)
#  - EV multiples compare enterprise value (value to ALL capital providers) with
#    metrics that belong to all capital providers (revenue, EBITDA).
#  - P/E compares equity value with a metric that belongs only to shareholders
#    (net income, which is after interest).
MULTIPLES = {
    "EV/Revenue": ("ev", "revenue"),
    "EV/EBITDA": ("ev", "ebitda"),
    "P/E": ("market_cap", "net_income"),
}


def compute_multiples(c: CompanyData) -> dict[str, float | None]:
    """Return each multiple for one company, or None when it isn't meaningful.

    A multiple is "NM" (not meaningful) when the denominator is missing or
    negative: a negative P/E says nothing about value, so we exclude it.
    """
    out: dict[str, float | None] = {}
    for name, (num_attr, den_attr) in MULTIPLES.items():
        num, den = getattr(c, num_attr), getattr(c, den_attr)
        out[name] = num / den if (num is not None and den is not None and den > 0) else None
    return out


def _quantile(values: list[float], q: float) -> float:
    """Linear-interpolation percentile, identical to Excel's QUARTILE.INC."""
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def peer_stats(peers: list[CompanyData]) -> dict[str, dict[str, float | None]]:
    """Mean / median / 25th / 75th percentile of each multiple across the peers."""
    stats: dict[str, dict[str, float | None]] = {}
    for name in MULTIPLES:
        vals = [m for p in peers if (m := compute_multiples(p)[name]) is not None]
        if not vals:
            stats[name] = {"mean": None, "median": None, "p25": None, "p75": None}
            continue
        stats[name] = {
            "mean": statistics.mean(vals),
            "median": statistics.median(vals),
            "p25": _quantile(vals, 0.25),
            "p75": _quantile(vals, 0.75),
        }
    return stats


def implied_share_price(target: CompanyData, multiple_name: str, multiple: float | None) -> float | None:
    """Apply a peer multiple to the target's metric to back into a share price.

    EV multiples give an implied ENTERPRISE value, so we bridge to equity:
        equity value = EV - debt + cash
    P/E gives equity value directly.
    """
    num_attr, den_attr = MULTIPLES[multiple_name]
    metric = getattr(target, den_attr)
    if multiple is None or metric is None or metric <= 0 or not target.shares:
        return None
    implied = multiple * metric
    if num_attr == "ev":
        implied = implied - target.total_debt + target.cash
    return implied / target.shares


def implied_price_ranges(target: CompanyData, stats: dict) -> dict[str, dict[str, float | None]]:
    """Low / mid / high implied price for each multiple (25th pct / median / 75th pct)."""
    return {
        name: {
            "low": implied_share_price(target, name, s["p25"]),
            "mid": implied_share_price(target, name, s["median"]),
            "high": implied_share_price(target, name, s["p75"]),
        }
        for name, s in stats.items()
    }
