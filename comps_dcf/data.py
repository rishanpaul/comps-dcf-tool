"""Fetch company financials from Yahoo Finance (via yfinance) and cache them locally.

Every company is reduced to a small, flat CompanyData record. The rest of the
project only ever sees CompanyData, so the data source could be swapped later
(e.g. for SEC filings) without touching the valuation code.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from comps_dcf import config

log = logging.getLogger(__name__)

# Fields a company MUST have to be valued at all.
REQUIRED_FIELDS = ("price", "shares", "revenue")


class MissingDataError(Exception):
    """Raised when a ticker lacks the minimum data needed for valuation."""


@dataclass
class CompanyData:
    ticker: str
    name: str
    price: float | None = None
    shares: float | None = None
    total_debt: float = 0.0          # Interest-bearing debt (excludes lease liabilities)
    cash: float = 0.0
    revenue: float | None = None     # Last twelve months (LTM)
    ebitda: float | None = None      # LTM
    net_income: float | None = None  # LTM, to common shareholders
    beta: float | None = None
    week52_low: float | None = None
    week52_high: float | None = None
    industry: str | None = None
    industry_key: str | None = None
    # Annual history, oldest -> newest: revenue, ebitda, da, capex, nwc, tax_rate, interest_expense
    history: dict[str, list] = field(default_factory=dict)

    @property
    def market_cap(self) -> float | None:
        """Equity value = share price x shares outstanding."""
        if self.price is None or self.shares is None:
            return None
        return self.price * self.shares

    @property
    def ev(self) -> float | None:
        """Enterprise value = equity value + debt - cash.

        EV is what it costs to buy the whole business: you pay the equity
        holders, take on the debt, but get to keep the cash.
        """
        if self.market_cap is None:
            return None
        return self.market_cap + self.total_debt - self.cash

    def missing_fields(self) -> list[str]:
        return [f for f in REQUIRED_FIELDS if getattr(self, f) in (None, 0)]


# ---------------------------------------------------------------------------
# Helpers for pulling values out of yfinance DataFrames
# ---------------------------------------------------------------------------

def _clean(x) -> float | None:
    """Convert to float, turning NaN / None / junk into None."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _row(df, *names: str, years: int = 3) -> list[float | None]:
    """Return the last `years` values of the first matching row, oldest -> newest."""
    if df is None or df.empty:
        return []
    for name in names:
        if name in df.index:
            series = df.loc[name].iloc[:years]           # yfinance columns are newest-first
            return [_clean(v) for v in reversed(series.tolist())]
    return []


def _latest(df, *names: str) -> float | None:
    vals = _row(df, *names, years=1)
    return vals[0] if vals else None


# Yahoo labels the same line differently across companies, so we try names in order.
REVENUE_ROWS = ("Total Revenue", "Operating Revenue")
# "Normalized EBITDA" strips out one-off items (restructuring, impairments), which is
# what analysts use for comps. Fall back to reported EBITDA, then EBIT + D&A.
EBITDA_ROWS = ("Normalized EBITDA", "EBITDA")
# Normalized income also strips one-offs (e.g. a big gain on an asset sale would make P/E look cheap).
NET_INCOME_ROWS = ("Normalized Income", "Net Income Common Stockholders", "Net Income")
DA_ROWS = ("Reconciled Depreciation", "Depreciation And Amortization In Income Statement")


def _ebitda_series(inc, periods: int) -> list[float | None]:
    ebitda = _row(inc, *EBITDA_ROWS, years=periods)
    if ebitda and all(v is not None for v in ebitda):
        return ebitda
    ebit, da = _row(inc, "EBIT", years=periods), _row(inc, *DA_ROWS, years=periods)
    if ebit and len(ebit) == len(da):
        return [e + d if e is not None and d is not None else None for e, d in zip(ebit, da)]
    return ebitda


def _ltm(quarterly_values: list[float | None]) -> float | None:
    """Last twelve months = sum of the four most recent quarters (None if any is missing)."""
    last4 = quarterly_values[-4:]
    if len(last4) < 4 or any(v is None for v in last4):
        return None
    return sum(last4)


def _fetch_from_yahoo(ticker: str) -> CompanyData:
    import yfinance as yf  # imported here so tests never need network access

    t = yf.Ticker(ticker)
    info = t.info or {}
    inc = t.income_stmt
    cf = t.cashflow
    bs = t.balance_sheet
    qbs = t.quarterly_balance_sheet  # most recent quarter for debt / cash

    # --- Debt: use balance-sheet debt EXCLUDING lease liabilities. ---
    # Under US GAAP, operating lease cost is already deducted in EBITDA, so
    # adding lease liabilities to EV would double count rent. This matters a
    # lot for restaurants and gyms, which lease most of their locations.
    bs_for_debt = qbs if qbs is not None and not qbs.empty else bs
    total_debt = _latest(bs_for_debt, "Total Debt")
    leases = _latest(bs_for_debt, "Capital Lease Obligations")
    if total_debt is not None and leases is not None:
        total_debt -= leases
    if total_debt is None:
        total_debt = _clean(info.get("totalDebt")) or 0.0

    cash = _latest(bs_for_debt, "Cash Cash Equivalents And Short Term Investments",
                   "Cash And Cash Equivalents")
    if cash is None:
        cash = _clean(info.get("totalCash")) or 0.0

    # --- Annual history for DCF assumptions (oldest -> newest) ---
    qinc = t.quarterly_income_stmt
    revenue_hist = _row(inc, *REVENUE_ROWS)
    capex_hist = [abs(v) if v is not None else None for v in _row(cf, "Capital Expenditure")]
    # Net working capital = operating current assets - operating current liabilities
    ca = _row(bs, "Current Assets")
    cash_hist = _row(bs, "Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")
    cl = _row(bs, "Current Liabilities")
    cur_debt = _row(bs, "Current Debt And Capital Lease Obligation", "Current Debt")
    nwc_hist = []
    for i in range(len(ca)):
        try:
            nwc_hist.append((ca[i] - (cash_hist[i] or 0)) - (cl[i] - (cur_debt[i] or 0)))
        except (TypeError, IndexError):
            nwc_hist.append(None)
    interest = [abs(v) if v is not None else None for v in _row(inc, "Interest Expense")]

    history = {
        "years": [str(c)[:4] for c in reversed(list(inc.columns[:3]))] if inc is not None and not inc.empty else [],
        "revenue": revenue_hist,
        "ebitda": _ebitda_series(inc, 3),
        "da": _row(cf, "Depreciation And Amortization", "Depreciation Amortization Depletion") or _row(inc, *DA_ROWS),
        "capex": capex_hist,
        "nwc": nwc_hist[-len(revenue_hist):] if revenue_hist else nwc_hist,
        "tax_rate": [v for v in _row(inc, "Tax Rate For Calcs") if v is not None],
        "interest_expense": interest,
    }

    # LTM figures from the last 4 quarters; fall back to Yahoo's summary fields.
    ltm_revenue = _ltm(_row(qinc, *REVENUE_ROWS, years=4))
    ltm_ebitda = _ltm(_ebitda_series(qinc, 4))
    ltm_net_income = _ltm(_row(qinc, *NET_INCOME_ROWS, years=4))

    price = _clean(info.get("currentPrice")) or _clean(info.get("regularMarketPrice"))
    return CompanyData(
        ticker=ticker.upper(),
        name=info.get("shortName") or info.get("longName") or ticker.upper(),
        price=price,
        shares=_clean(info.get("sharesOutstanding")),
        total_debt=total_debt,
        cash=cash,
        revenue=ltm_revenue or _clean(info.get("totalRevenue")) or (revenue_hist[-1] if revenue_hist else None),
        ebitda=ltm_ebitda if ltm_ebitda is not None else _clean(info.get("ebitda")),
        net_income=ltm_net_income if ltm_net_income is not None else _clean(info.get("netIncomeToCommon")),
        beta=_clean(info.get("beta")),
        week52_low=_clean(info.get("fiftyTwoWeekLow")),
        week52_high=_clean(info.get("fiftyTwoWeekHigh")),
        industry=info.get("industry"),
        industry_key=info.get("industryKey"),
        history=history,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _cache_path(ticker: str, cache_dir: str | Path) -> Path:
    return Path(cache_dir) / f"{ticker.upper()}.json"


def get_company(ticker: str, refresh: bool = False, cache_dir: str | Path = config.CACHE_DIR) -> CompanyData:
    """Return CompanyData for a ticker, using the local JSON cache when it is fresh.

    Raises MissingDataError if the ticker lacks price, shares or revenue.
    """
    path = _cache_path(ticker, cache_dir)
    max_age = config.CACHE_MAX_AGE_HOURS * 3600
    if not refresh and path.exists() and time.time() - path.stat().st_mtime < max_age:
        company = CompanyData(**json.loads(path.read_text()))
    else:
        try:
            company = _fetch_from_yahoo(ticker)
        except Exception as exc:  # network errors, delisted tickers, Yahoo changes...
            raise MissingDataError(f"{ticker}: could not download data ({exc})") from exc
        if not company.missing_fields():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(company), indent=2))

    missing = company.missing_fields()
    if missing:
        raise MissingDataError(f"{ticker}: missing {', '.join(missing)}")
    return company


def get_peers(tickers: list[str], refresh: bool = False, cache_dir: str | Path = config.CACHE_DIR) -> list[CompanyData]:
    """Fetch every peer; warn about and skip any that lack usable data."""
    peers = []
    for t in tickers:
        try:
            peers.append(get_company(t, refresh=refresh, cache_dir=cache_dir))
        except MissingDataError as exc:
            log.warning("Skipping peer %s", exc)
    return peers
