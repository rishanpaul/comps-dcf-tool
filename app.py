"""Streamlit web app for comps-dcf-tool.

Run with:
    streamlit run app.py

It reuses exactly the same valuation code as the command-line tool; this file
only handles inputs and display.
"""

from __future__ import annotations

import io

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from comps_dcf import comps
from comps_dcf.data import MissingDataError, get_company
from comps_dcf.excel_writer import create_workbook
from comps_dcf.peers import suggest_peers
from comps_dcf.valuation import ValuationResult, football_field, run_valuation

NAVY = "#2F5597"
INK = "#1F2937"
MUTED = "#6B7280"

st.set_page_config(page_title="Comps + DCF Valuation", layout="wide")


# ---------------------------------------------------------------------------
# Cached wrappers (Streamlit re-runs the script on every click)
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner="Finding similar companies...", ttl=3600)
def cached_suggestions(ticker: str) -> tuple[str | None, list[tuple[str, str]]]:
    return suggest_peers(get_company(ticker))


@st.cache_data(show_spinner="Pulling financials and running the valuation...", ttl=3600)
def cached_valuation(ticker: str, peers: tuple[str, ...], scenario: str) -> ValuationResult:
    return run_valuation(ticker, list(peers), scenario=scenario)


def workbook_bytes(r: ValuationResult) -> bytes:
    buf = io.BytesIO()
    create_workbook(r.target, r.peers, r.assumptions, r.skipped, r.warnings).save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def money(x):
    return "NM" if x is None else f"${x:,.2f}"


def mult(x):
    return "NM" if x is None else f"{x:.1f}x"


def pct(x, digits=1):
    return "NM" if x is None else f"{x:.{digits}%}"


def comps_table(r: ValuationResult) -> pd.DataFrame:
    rows = []
    for c in [r.target] + r.peers:
        m = comps.compute_multiples(c)
        rows.append({
            "Ticker": c.ticker + (" (target)" if c is r.target else ""),
            "Company": c.name,
            "Price": money(c.price),
            "Market Cap ($mm)": f"{c.market_cap / 1e6:,.0f}",
            "EV ($mm)": f"{c.ev / 1e6:,.0f}",
            "Revenue ($mm)": f"{c.revenue / 1e6:,.0f}",
            "EBITDA ($mm)": "NM" if c.ebitda is None else f"{c.ebitda / 1e6:,.0f}",
            "Net Income ($mm)": "NM" if c.net_income is None else f"{c.net_income / 1e6:,.0f}",
            "EV/Revenue": mult(m["EV/Revenue"]),
            "EV/EBITDA": mult(m["EV/EBITDA"]),
            "P/E": mult(m["P/E"]),
        })
    for stat, label in [("mean", "Peer mean"), ("median", "Peer median")]:
        rows.append({"Ticker": label, **{k: mult(r.stats[k][stat]) for k in comps.MULTIPLES}})
    return pd.DataFrame(rows).fillna("")


def football_chart(r: ValuationResult) -> go.Figure:
    ranges = football_field(r)
    labels = [m for m, _, _ in ranges]
    fig = go.Figure(go.Bar(
        y=labels, x=[hi - lo for _, lo, hi in ranges], base=[lo for _, lo, _ in ranges],
        orientation="h", marker=dict(color=NAVY, cornerradius=4), width=0.55,
        customdata=[(lo, hi) for _, lo, hi in ranges],
        hovertemplate="<b>%{y}</b><br>$%{customdata[0]:.2f} to $%{customdata[1]:.2f}<extra></extra>",
        showlegend=False,
    ))
    # Direct labels at both ends of each bar
    for m, lo, hi in ranges:
        fig.add_annotation(x=lo, y=m, text=f"${lo:,.2f}", xanchor="right", showarrow=False,
                           xshift=-4, font=dict(size=11, color=MUTED))
        fig.add_annotation(x=hi, y=m, text=f"${hi:,.2f}", xanchor="left", showarrow=False,
                           xshift=4, font=dict(size=11, color=MUTED))
    price = r.target.price
    fig.add_vline(x=price, line=dict(color=INK, width=2, dash="dash"))
    fig.add_annotation(x=price, y=1.02, yref="paper", text=f"Current price ${price:,.2f}", showarrow=False,
                       font=dict(size=12, color=INK), yanchor="bottom")
    hi_all = max([hi for _, _, hi in ranges] + [price])
    fig.update_layout(
        height=90 + 48 * len(ranges), margin=dict(l=10, r=30, t=40, b=30),
        plot_bgcolor="white", paper_bgcolor="white", font=dict(color=INK),
        xaxis=dict(title="Implied share price ($)", tickprefix="$", gridcolor="#EEF0F3", zeroline=False,
                   range=[0, hi_all * 1.15]),
        yaxis=dict(autorange="reversed", showgrid=False),
    )
    return fig


def sensitivity_frame(grid, col_fmt) -> pd.DataFrame:
    df = pd.DataFrame(grid.values, index=[f"{w:.1%}" for w in grid.rows], columns=[col_fmt(c) for c in grid.cols])
    df.index.name = "WACC"
    return df


# ---------------------------------------------------------------------------
# Sidebar inputs
# ---------------------------------------------------------------------------

st.sidebar.title("Comps + DCF")
ticker = st.sidebar.text_input("Target ticker", value="WEN").strip().upper()

if "peers_text" not in st.session_state:
    st.session_state.peers_text = "MCD,QSR,YUM,JACK,DPZ"
if st.sidebar.button("Suggest peers from same industry", use_container_width=True):
    try:
        industry, sugg = cached_suggestions(ticker)
        if sugg:
            st.session_state.peers_text = ",".join(t for t, _ in sugg)
            st.sidebar.success(f"Suggested from Yahoo's '{industry}' industry. Edit the list below if needed.")
        else:
            st.sidebar.warning("No suggestions available for this ticker.")
    except MissingDataError as e:
        st.sidebar.error(str(e))

peers_text = st.sidebar.text_area("Peers (comma-separated)", key="peers_text", height=80)
scenario = st.sidebar.radio("DCF scenario", ["bear", "base", "bull"], index=1, horizontal=True,
                            help="Bear: -2% growth, -1.5% margin each year. Bull: the opposite.")
run = st.sidebar.button("Run valuation", type="primary", use_container_width=True)
st.sidebar.caption("Data: Yahoo Finance via yfinance, cached for 24h. Educational project, not investment advice.")

peers = tuple(p.strip().upper() for p in peers_text.replace(" ", ",").split(",") if p.strip())

if run:
    st.session_state.request = (ticker, peers, scenario)

if "request" not in st.session_state:
    st.title("Comparable Companies + DCF Valuation")
    st.write("Enter a ticker and peers in the sidebar (or let the app suggest peers), then click **Run valuation**.")
    st.stop()

try:
    r = cached_valuation(*st.session_state.request)
except MissingDataError as e:
    st.error(f"Cannot value the target: {e}")
    st.stop()

# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
t, a = r.target, r.assumptions
st.title(f"{t.name} ({t.ticker})")
st.caption(f"{t.industry or ''}  |  Peers: {', '.join(p.ticker for p in r.peers)}  |  "
           f"Scenario: {a.scenario}")

ev_ebitda_mid = r.implied["EV/EBITDA"]["mid"]
cols = st.columns(4)
cols[0].metric("Current price", money(t.price))
for col, label, val in [(cols[1], "DCF: perpetuity growth", r.price_perpetuity),
                        (cols[2], "DCF: exit multiple", r.price_exit),
                        (cols[3], "Comps: EV/EBITDA median", ev_ebitda_mid)]:
    col.metric(label, money(val), None if val is None else f"{val / t.price - 1:+.1%} vs current")

st.download_button("Download Excel model (live formulas)", data=workbook_bytes(r),
                   file_name=f"{t.ticker}_valuation_{a.scenario}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")

if r.warnings:
    with st.expander(f"Things to check ({len(r.warnings)})", expanded=False):
        for w in r.warnings:
            st.markdown(f"- {w}")

tab_ff, tab_comps, tab_dcf, tab_sens = st.tabs(["Football field", "Comps", "DCF", "Sensitivity"])

with tab_ff:
    st.plotly_chart(football_chart(r), use_container_width=True)
    st.dataframe(pd.DataFrame([(m, money(lo), money(hi)) for m, lo, hi in football_field(r)],
                              columns=["Method", "Low", "High"]), hide_index=True, use_container_width=True)

with tab_comps:
    st.dataframe(comps_table(r), hide_index=True, use_container_width=True)
    st.subheader("Implied share price for the target")
    st.dataframe(pd.DataFrame([
        {"Multiple": k, "25th pct": mult(r.stats[k]["p25"]), "Median": mult(r.stats[k]["median"]),
         "75th pct": mult(r.stats[k]["p75"]), "Implied low": money(v["low"]), "Implied mid": money(v["mid"]),
         "Implied high": money(v["high"])} for k, v in r.implied.items()]), hide_index=True,
        use_container_width=True)
    if r.skipped:
        st.info(f"Skipped (missing data): {', '.join(r.skipped)}")

with tab_dcf:
    left, right = st.columns([1, 2])
    with left:
        st.subheader("Key assumptions")
        st.dataframe(pd.DataFrame([
            ("WACC", pct(r.wacc, 2)), ("Beta (Blume-adj. peer median)", f"{a.beta:.2f}"),
            ("Risk-free rate", pct(a.risk_free_rate, 2)), ("Equity risk premium", pct(a.equity_risk_premium, 2)),
            ("Pre-tax cost of debt", pct(a.pre_tax_cost_of_debt, 2)), ("Tax rate", pct(a.tax_rate)),
            ("Terminal growth", pct(a.terminal_growth, 2)), ("Exit EV/EBITDA", mult(a.exit_multiple)),
        ], columns=["Assumption", "Value"]), hide_index=True, use_container_width=True)
        st.caption("Change any assumption in the downloaded Excel file: every cell there is a live formula.")
    with right:
        st.subheader("Unlevered free cash flow ($mm)")
        proj = pd.DataFrame(r.projection).T
        proj.columns = [f"Year {i}" for i in range(1, len(r.projection) + 1)]
        proj = proj.rename(index={"revenue": "Revenue", "growth": "Growth", "ebitda": "EBITDA",
                                  "margin": "EBITDA margin", "da": "D&A", "ebit": "EBIT", "taxes": "Taxes",
                                  "capex": "Capex", "delta_nwc": "Increase in NWC", "ufcf": "Unlevered FCF"})
        shown = proj.copy().astype(object)
        for idx in shown.index:
            is_pct = idx in ("Growth", "EBITDA margin")
            shown.loc[idx] = [pct(v) if is_pct else f"{v / 1e6:,.1f}" for v in proj.loc[idx]]
        st.dataframe(shown, use_container_width=True)
        st.write(f"**Implied share price:** perpetuity growth {money(r.price_perpetuity)}, "
                 f"exit multiple {money(r.price_exit)}")

with tab_sens:
    st.caption(f"Implied share price (current: {money(t.price)}). Rows: WACC. Centre cell = base case. "
               "Colour runs red (lower) to green (higher); extreme corners are clipped so one outlier "
               "doesn't wash out the rest.")
    for title, grid, fmt in [("Perpetuity growth: WACC vs terminal growth", r.sens_growth, lambda g: f"{g:.1%}"),
                             ("Exit multiple: WACC vs exit EV/EBITDA", r.sens_multiple, lambda m: f"{m:.1f}x")]:
        st.subheader(title)
        df = sensitivity_frame(grid, fmt)
        vals = df.stack()
        st.dataframe(df.style.format("${:,.2f}").background_gradient(
            cmap="RdYlGn", axis=None, vmin=vals.quantile(0.1), vmax=vals.quantile(0.9)),
            use_container_width=True)
