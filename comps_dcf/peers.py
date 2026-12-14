"""Suggest peer companies automatically.

Bankers pick comps by business model first, size second. We approximate that:
  1. Look up the target's industry on Yahoo Finance (e.g. "Restaurants").
  2. For every company Yahoo lists in that industry, compare its business
     description with the target's using cosine similarity on word counts
     (a classic text-similarity measure: 1 = identical wording, 0 = no overlap).
  3. Suggest the most similar companies.

If descriptions are unavailable we fall back to ranking by size similarity.
Yahoo's industry buckets are coarse ("Leisure" mixes gyms with toy makers),
so suggestions are always shown to the user to confirm or edit.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from comps_dcf.data import CompanyData

# Common words that say nothing about the business model
STOPWORDS = set("""
the and of in its to a for as well is was on by with an or company inc corporation also be it that are
at from which other through under name names brand brands operates provides offers founded headquartered
incorporated has have their this into ltd llc holdings group addition including include includes such
""".split())


def word_counts(text: str | None) -> Counter:
    words = re.findall(r"[a-z]+", (text or "").lower())
    return Counter(w for w in words if len(w) > 2 and w not in STOPWORDS)


def cosine_similarity(a: Counter, b: Counter) -> float:
    """cos(angle) between two word-count vectors: dot(a, b) / (|a| * |b|)."""
    dot = sum(a[w] * b[w] for w in a if w in b)
    norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def rank_by_description(target_text: str, candidates: dict[str, str], n: int = 5) -> list[str]:
    """Tickers whose business description is most similar to the target's."""
    t = word_counts(target_text)
    scores = {tic: cosine_similarity(t, word_counts(desc)) for tic, desc in candidates.items() if desc}
    return sorted(scores, key=scores.get, reverse=True)[:n]


def rank_by_size(weights: dict[str, float], target: str, n: int = 5) -> list[str]:
    """Fallback: the n companies closest in market cap (log distance) to the target."""
    others = {t: w for t, w in weights.items() if t != target and w and w > 0}
    if weights.get(target):
        tw = weights[target]
        return sorted(others, key=lambda t: abs(math.log(others[t] / tw)))[:n]
    return sorted(others, key=others.get, reverse=True)[:n]


def suggest_peers(target: CompanyData, n: int = 5) -> tuple[str | None, list[tuple[str, str]]]:
    """Return (industry name, [(ticker, company name), ...]) for the target."""
    if not target.industry_key:
        return target.industry, []
    import yfinance as yf

    try:
        table = yf.Industry(target.industry_key).top_companies
    except Exception:  # network / Yahoo schema changes: no suggestions rather than a crash
        return target.industry, []
    if table is None or table.empty:
        return target.industry, []

    names = {str(s).upper(): name for s, name in table["name"].items()}
    # Skip foreign listings (tickers with a dot, e.g. BFIT.AS) - they report in other currencies
    universe = [t for t in names if t != target.ticker and "." not in t]

    def description(ticker: str) -> str:
        try:
            return yf.Ticker(ticker).info.get("longBusinessSummary") or ""
        except Exception:
            return ""

    target_desc = description(target.ticker)
    picks = []
    if target_desc:
        picks = rank_by_description(target_desc, {t: description(t) for t in universe}, n)
    if not picks:
        weights = {str(s).upper(): float(w) for s, w in table["market weight"].items() if w == w}
        picks = rank_by_size({t: w for t, w in weights.items() if "." not in t}, target.ticker, n)
    return target.industry, [(t, names.get(t, t)) for t in picks]
