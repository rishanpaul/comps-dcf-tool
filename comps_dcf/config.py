"""Market-wide assumptions and defaults, kept in one place so they are easy to update.

These are NOT company specific. Update them when market conditions change
(e.g. check the current 10-year Treasury yield before using the model).
"""

# --- Cost of capital inputs (CAPM) ---
RISK_FREE_RATE = 0.0425        # ~10-year US Treasury yield
EQUITY_RISK_PREMIUM = 0.055    # Expected market return above the risk-free rate
DEFAULT_BETA = 1.0             # Used when yfinance has no beta
# Blume adjustment: raw betas drift toward 1.0 over time, so adjusted = 2/3 raw + 1/3 * 1.0
BLUME_WEIGHT = 2 / 3
DEFAULT_COST_OF_DEBT = 0.06    # Pre-tax, used when interest expense / debt is unavailable
# Minimum spread over the risk-free rate for new borrowing. Old fixed-rate debt can show a
# historical interest rate below what the company would pay to borrow today.
MIN_DEBT_SPREAD = 0.0175
DEFAULT_TAX_RATE = 0.21        # US federal statutory rate

# --- DCF defaults ---
TERMINAL_GROWTH = 0.025        # Long-run growth, roughly inflation + a little real growth
LONG_RUN_REVENUE_GROWTH = 0.03 # Year-5 growth that the forecast fades toward
PROJECTION_YEARS = 5

# --- Scenario adjustments (added to the base-case assumptions every year) ---
SCENARIOS = {
    "bear": {"growth": -0.02, "margin": -0.015},
    "base": {"growth": 0.0, "margin": 0.0},
    "bull": {"growth": 0.02, "margin": 0.015},
}

# --- Data cache ---
CACHE_DIR = ".cache"
CACHE_MAX_AGE_HOURS = 24
