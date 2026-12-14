"""Build the Excel valuation workbook.

Every calculated number is written as a LIVE Excel formula, so changing an
input (blue cell) flows through the whole model, the sensitivity tables, the
football field chart and the summary.

Colour convention (standard in banking):
    blue font  = hard-coded input        black font = formula
    green font = link to another sheet
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from comps_dcf import config
from comps_dcf.data import CompanyData
from comps_dcf.dcf import DCFAssumptions

MM = 1e6  # Workbook shows $ in millions

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------
NAVY = "1F3864"
F_TITLE = Font(bold=True, size=14, color=NAVY)
F_NOTE = Font(italic=True, size=9, color="595959")
F_HEADER = Font(bold=True, color="FFFFFF")
F_BOLD = Font(bold=True)
F_INPUT = Font(color="0000FF")
F_LINK = Font(color="008000")
FILL_HEADER = PatternFill("solid", fgColor=NAVY)
FILL_SECTION = PatternFill("solid", fgColor="D9E1F2")
FILL_INPUT = PatternFill("solid", fgColor="FFF2CC")
FILL_TARGET = PatternFill("solid", fgColor="E2EFDA")
FILL_KEY = PatternFill("solid", fgColor="FCE4D6")
THIN = Side(style="thin", color="808080")
BORDER_TOP = Border(top=THIN)

FMT_MM = '#,##0.0_);(#,##0.0);"-"_)'
FMT_PRICE = '$#,##0.00_);($#,##0.00)'
FMT_PCT = '0.0%_);(0.0%)'
FMT_MULT = '0.0"x"'
FMT_NUM = '0.00'


def _title(ws: Worksheet, title: str, note: str) -> None:
    ws["A1"] = title
    ws["A1"].font = F_TITLE
    ws["A2"] = note
    ws["A2"].font = F_NOTE


def _header(ws: Worksheet, row: int, labels: list[str], start_col: int = 1) -> None:
    for i, label in enumerate(labels):
        c = ws.cell(row=row, column=start_col + i, value=label)
        c.font, c.fill = F_HEADER, FILL_HEADER
        c.alignment = Alignment(horizontal="center", wrap_text=True, vertical="center")


def _section(ws: Worksheet, row: int, text: str, width: int) -> None:
    for c in range(1, width + 1):
        ws.cell(row=row, column=c).fill = FILL_SECTION
    ws.cell(row=row, column=1, value=text).font = F_BOLD


def _put(ws: Worksheet, ref: str, value, fmt: str | None = None, font: Font | None = None,
         fill: PatternFill | None = None):
    c = ws[ref]
    c.value = value
    if fmt:
        c.number_format = fmt
    if font:
        c.font = font
    if fill:
        c.fill = fill
    return c


def _inp(ws: Worksheet, ref: str, value, fmt: str | None = None):
    """Write an input cell: blue font on a light yellow fill."""
    return _put(ws, ref, value, fmt, F_INPUT, FILL_INPUT)


def _mm(x: float | None):
    return None if x is None else x / MM


# ---------------------------------------------------------------------------
# Comps sheet
# ---------------------------------------------------------------------------

def _write_comps(wb: Workbook, target: CompanyData, peers: list[CompanyData]) -> dict:
    ws = wb.create_sheet("Comps")
    _title(ws, f"Comparable Company Analysis: {target.name} ({target.ticker})",
           f"Source: Yahoo Finance via yfinance, {date.today():%b %d, %Y}. $ in millions except per-share. "
           "Financials are last twelve months (LTM). Debt excludes lease liabilities. NM = not meaningful (negative or missing).")

    headers = ["Ticker", "Company", "Share Price", "Shares (mm)", "Market Cap", "Total Debt", "Cash",
               "Enterprise Value", "Revenue", "EBITDA", "Net Income", "EV / Revenue", "EV / EBITDA", "P / E"]
    _header(ws, 4, headers)
    ws.row_dimensions[4].height = 30

    def company_row(r: int, c: CompanyData) -> None:
        _inp(ws, f"A{r}", c.ticker)
        _inp(ws, f"B{r}", c.name)
        _inp(ws, f"C{r}", c.price, FMT_PRICE)
        _inp(ws, f"D{r}", _mm(c.shares), FMT_MM)
        _put(ws, f"E{r}", f"=C{r}*D{r}", FMT_MM)                       # Market cap = price x shares
        _inp(ws, f"F{r}", _mm(c.total_debt), FMT_MM)
        _inp(ws, f"G{r}", _mm(c.cash), FMT_MM)
        _put(ws, f"H{r}", f"=E{r}+F{r}-G{r}", FMT_MM)                  # EV = equity + debt - cash
        _inp(ws, f"I{r}", _mm(c.revenue), FMT_MM)
        _inp(ws, f"J{r}", _mm(c.ebitda), FMT_MM)
        _inp(ws, f"K{r}", _mm(c.net_income), FMT_MM)
        # Multiples are NM when the denominator is not positive
        _put(ws, f"L{r}", f'=IF(N(I{r})>0,H{r}/I{r},"NM")', FMT_MULT)
        _put(ws, f"M{r}", f'=IF(N(J{r})>0,H{r}/J{r},"NM")', FMT_MULT)
        _put(ws, f"N{r}", f'=IF(N(K{r})>0,E{r}/K{r},"NM")', FMT_MULT)
        for cc in "LMN":
            ws[f"{cc}{r}"].alignment = Alignment(horizontal="right")

    # Target (shown for reference, NOT included in the peer statistics)
    ws["A5"].value = None
    company_row(5, target)
    for c in range(1, 15):
        ws.cell(row=5, column=c).fill = FILL_TARGET
    ws["A5"].font = Font(bold=True, color="0000FF")

    _section(ws, 6, "Peer group", 14)
    first = 7
    for i, p in enumerate(peers):
        company_row(first + i, p)
    last = first + len(peers) - 1

    # Peer statistics: AVERAGE/MEDIAN/QUARTILE skip "NM" text automatically
    stat_rows = {}
    r = last + 1
    for label, fn in [("Mean", "AVERAGE({rng})"), ("Median", "MEDIAN({rng})"),
                      ("25th Percentile", "QUARTILE({rng},1)"), ("75th Percentile", "QUARTILE({rng},3)")]:
        ws.cell(row=r, column=2, value=label).font = F_BOLD
        for cc in "LMN":
            rng = f"{cc}{first}:{cc}{last}"
            _put(ws, f"{cc}{r}", f'=IFERROR({fn.format(rng=rng)},"NM")', FMT_MULT, F_BOLD)
        for c in range(1, 15):
            ws.cell(row=r, column=c).border = BORDER_TOP if label == "Mean" else Border()
        stat_rows[label] = r
        r += 1

    # Implied share price for the target
    r += 1
    _section(ws, r, "Implied share price for target (peer multiple x target metric, bridged to equity)", 14)
    r += 1
    _header(ws, r, ["Multiple", "Target Metric", "25th Pct", "Median", "75th Pct",
                    "Implied Low", "Implied Mid", "Implied High"])
    ws.row_dimensions[r].height = 30
    r += 1
    implied = {}
    for name, mcol, metric_col, is_ev in [("EV / Revenue", "L", "I", True), ("EV / EBITDA", "M", "J", True),
                                         ("P / E", "N", "K", False)]:
        ws.cell(row=r, column=1, value=name).font = F_BOLD
        _put(ws, f"B{r}", f"={metric_col}5", FMT_MM)
        for src_label, dest in [("25th Percentile", "C"), ("Median", "D"), ("75th Percentile", "E")]:
            _put(ws, f"{dest}{r}", f"={mcol}{stat_rows[src_label]}", FMT_MULT)
        for mult_col, dest in [("C", "F"), ("D", "G"), ("E", "H")]:
            if is_ev:
                # implied EV - debt + cash = implied equity value; / shares = price
                body = f"({mult_col}{r}*$B{r}-$F$5+$G$5)/$D$5"
            else:
                body = f"{mult_col}{r}*$B{r}/$D$5"
            _put(ws, f"{dest}{r}", f'=IF(AND(ISNUMBER({mult_col}{r}),N($B{r})>0),{body},"NM")', FMT_PRICE)
            ws[f"{dest}{r}"].alignment = Alignment(horizontal="right")
        implied[name] = r
        r += 1
    ws.cell(row=r, column=1, value="Average of median-implied prices").font = F_BOLD
    first_imp, last_imp = min(implied.values()), max(implied.values())
    _put(ws, f"G{r}", f'=IFERROR(AVERAGE(G{first_imp}:G{last_imp}),"NM")', FMT_PRICE, F_BOLD, FILL_KEY)

    widths = [13, 30, 11, 11, 12, 11, 11, 13, 12, 11, 11, 11, 11, 9]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[col(i)].width = w
    ws.freeze_panes = "C5"

    return {
        "ev_ebitda_median": f"Comps!$M${stat_rows['Median']}",
        "implied_rows": implied,
        "avg_implied": f"Comps!$G${r}",
    }


# ---------------------------------------------------------------------------
# DCF sheet
# ---------------------------------------------------------------------------
# Fixed row layout so the formulas below are easy to read and audit.
R_PRICE, R_SHARES, R_DEBT, R_CASH, R_MCAP = 5, 6, 7, 8, 9
R_SCENARIO = 11
# Scenario table lives at I4:K9 (header, bear, base, bull, selected adjustment)
SCEN_TABLE, SCEN_SELECTED = "$I$6:$K$8", 9
R_GROWTH, R_MARGIN, R_DA, R_CAPEX, R_NWC, R_TAX = 12, 13, 14, 15, 16, 17
R_RF, R_BETA, R_ERP, R_KE, R_KD, R_KD_AT, R_WE, R_WD, R_WACC = 20, 21, 22, 23, 24, 25, 26, 27, 28
R_TG, R_EXIT = 31, 32
R_PROJ_HDR = 34
(R_REV, R_REV_G, R_EBITDA, R_EBITDA_M, R_DA_P, R_EBIT, R_TAXES, R_NOPAT, R_ADD_DA, R_CAPEX_P,
 R_NWC_P, R_UFCF, R_PERIOD, R_DF, R_PV) = range(35, 50)
R_VAL_HDR = 51
(R_SUM_PV, R_TV, R_PV_TV, R_EV, R_LESS_DEBT, R_PLUS_CASH, R_EQUITY, R_IMPLIED, R_UPSIDE,
 R_TV_PCT, R_IMPL_MULT, R_IMPL_G) = range(52, 64)
R_BLENDED = 65
YEARS = ["C", "D", "E", "F", "G"]  # Projection columns; B = last actual year


def _write_dcf(wb: Workbook, target: CompanyData, a: DCFAssumptions, comps_refs: dict) -> dict:
    ws = wb.create_sheet("DCF")
    _title(ws, f"Discounted Cash Flow: {target.name} ({target.ticker})",
           "$ in millions except per-share. Blue cells on yellow are inputs: change them and everything recalculates. "
           "Green = linked from the Comps sheet.")

    # --- Market data (linked from the Comps sheet so there is one source of truth) ---
    _section(ws, 4, "Market data", 7)
    for row, label, ref, fmt in [(R_PRICE, "Current share price", "Comps!C5", FMT_PRICE),
                                 (R_SHARES, "Shares outstanding (mm)", "Comps!D5", FMT_MM),
                                 (R_DEBT, "Total debt (ex-leases)", "Comps!F5", FMT_MM),
                                 (R_CASH, "Cash & equivalents", "Comps!G5", FMT_MM)]:
        ws[f"A{row}"] = label
        _put(ws, f"B{row}", f"={ref}", fmt, F_LINK)
    ws[f"A{R_MCAP}"] = "Market capitalization"
    _put(ws, f"B{R_MCAP}", f"=B{R_PRICE}*B{R_SHARES}", FMT_MM)

    # --- Operating assumptions ---
    _section(ws, 10, "Operating assumptions", 7)
    for i, cl in enumerate(YEARS):
        _put(ws, f"{cl}10", f"Year {i + 1}", font=F_BOLD).alignment = Alignment(horizontal="right")
    # --- Scenario selector: a dropdown that shifts growth and margins ---
    ws[f"A{R_SCENARIO}"] = "Scenario (pick bear / base / bull)"
    ws[f"A{R_SCENARIO}"].font = F_BOLD
    _inp(ws, f"B{R_SCENARIO}", a.scenario).alignment = Alignment(horizontal="right")
    ws[f"B{R_SCENARIO}"].font = Font(bold=True, color="0000FF")
    dv = DataValidation(type="list", formula1='"bear,base,bull"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"B{R_SCENARIO}")
    ws["I4"] = "Scenario adjustments (added to base case every year)"
    ws["I4"].font = F_BOLD
    _header(ws, 5, ["Scenario", "Growth adj.", "Margin adj."], start_col=9)
    for i, (name, adj) in enumerate(config.SCENARIOS.items()):
        r = 6 + i
        ws[f"I{r}"] = name
        _inp(ws, f"J{r}", adj["growth"], FMT_PCT)
        _inp(ws, f"K{r}", adj["margin"], FMT_PCT)
    ws[f"I{SCEN_SELECTED}"] = "Selected"
    ws[f"I{SCEN_SELECTED}"].font = F_BOLD
    _put(ws, f"J{SCEN_SELECTED}", f"=VLOOKUP($B${R_SCENARIO},{SCEN_TABLE},2,FALSE)", FMT_PCT, F_BOLD)
    _put(ws, f"K{SCEN_SELECTED}", f"=VLOOKUP($B${R_SCENARIO},{SCEN_TABLE},3,FALSE)", FMT_PCT, F_BOLD)

    ws[f"A{R_GROWTH}"] = "Revenue growth (base case)"
    ws[f"A{R_MARGIN}"] = "EBITDA margin (base case)"
    ws[f"A{R_CAPEX}"] = "Capex (% of revenue, fades to D&A)"
    for i, cl in enumerate(YEARS):
        _inp(ws, f"{cl}{R_GROWTH}", round(a.revenue_growth[i], 4), FMT_PCT)
        _inp(ws, f"{cl}{R_MARGIN}", round(a.ebitda_margin[i], 4), FMT_PCT)
        _inp(ws, f"{cl}{R_CAPEX}", round(a.capex_pct_revenue[i], 4), FMT_PCT)
    for row, label, val in [(R_DA, "D&A (% of revenue)", a.da_pct_revenue),
                            (R_NWC, "Net working capital (% of revenue)", a.nwc_pct_revenue),
                            (R_TAX, "Tax rate", a.tax_rate)]:
        ws[f"A{row}"] = label
        _inp(ws, f"B{row}", round(val, 4), FMT_PCT)

    # --- WACC ---
    _section(ws, 19, "Discount rate (WACC)", 7)
    ws[f"A{R_RF}"] = "Risk-free rate (10-yr Treasury)"
    _inp(ws, f"B{R_RF}", a.risk_free_rate, "0.00%")
    ws[f"A{R_BETA}"] = "Beta (Blume-adjusted peer median)"
    _inp(ws, f"B{R_BETA}", round(a.beta, 2), FMT_NUM)
    if target.beta is not None:
        ws[f"C{R_BETA}"] = f"<- {target.ticker}'s own Yahoo beta is {target.beta:.2f}"
        ws[f"C{R_BETA}"].font = F_NOTE
    ws[f"A{R_ERP}"] = "Equity risk premium"
    _inp(ws, f"B{R_ERP}", a.equity_risk_premium, FMT_PCT)
    ws[f"A{R_KE}"] = "Cost of equity (CAPM: Rf + Beta x ERP)"
    _put(ws, f"B{R_KE}", f"=B{R_RF}+B{R_BETA}*B{R_ERP}", FMT_PCT)
    ws[f"A{R_KD}"] = "Pre-tax cost of debt"
    _inp(ws, f"B{R_KD}", round(a.pre_tax_cost_of_debt, 4), FMT_PCT)
    ws[f"A{R_KD_AT}"] = "After-tax cost of debt (interest is tax deductible)"
    _put(ws, f"B{R_KD_AT}", f"=B{R_KD}*(1-B{R_TAX})", FMT_PCT)
    ws[f"A{R_WE}"] = "Equity weight  E / (D + E)"
    _put(ws, f"B{R_WE}", f"=B{R_MCAP}/(B{R_MCAP}+B{R_DEBT})", FMT_PCT)
    ws[f"A{R_WD}"] = "Debt weight  D / (D + E)"
    _put(ws, f"B{R_WD}", f"=B{R_DEBT}/(B{R_MCAP}+B{R_DEBT})", FMT_PCT)
    ws[f"A{R_WACC}"] = "WACC"
    ws[f"A{R_WACC}"].font = F_BOLD
    _put(ws, f"B{R_WACC}", f"=B{R_WE}*B{R_KE}+B{R_WD}*B{R_KD_AT}", FMT_PCT, F_BOLD, FILL_KEY)

    # --- Terminal value ---
    _section(ws, 30, "Terminal value", 7)
    ws[f"A{R_TG}"] = "Perpetuity growth rate"
    _inp(ws, f"B{R_TG}", a.terminal_growth, FMT_PCT)
    ws[f"A{R_EXIT}"] = "Exit EV / EBITDA multiple"
    _put(ws, f"B{R_EXIT}", f"={comps_refs['ev_ebitda_median']}", FMT_MULT, F_LINK, FILL_INPUT)
    ws[f"C{R_EXIT}"] = "<- peer median by default; type over it to change"
    ws[f"C{R_EXIT}"].font = F_NOTE

    # --- Projection ---
    _header(ws, R_PROJ_HDR, ["($ in millions)", "LTM Actual"] + [f"Year {i}" for i in range(1, 6)])
    ws[f"A{R_REV}"] = "Revenue"
    _inp(ws, f"B{R_REV}", round(_mm(a.base_revenue), 1), FMT_MM)
    labels = {
        R_REV_G: "  % growth (incl. scenario)", R_EBITDA: "EBITDA", R_EBITDA_M: "  % margin (incl. scenario)", R_DA_P: "Less: D&A",
        R_EBIT: "EBIT", R_TAXES: "Less: Taxes on EBIT", R_NOPAT: "NOPAT (after-tax operating profit)",
        R_ADD_DA: "Plus: D&A (non-cash)", R_CAPEX_P: "Less: Capex", R_NWC_P: "Less: Increase in NWC",
        R_UFCF: "Unlevered free cash flow", R_PERIOD: "Discount period (years)",
        R_DF: "Discount factor  1 / (1 + WACC)^t", R_PV: "PV of free cash flow",
    }
    for row, label in labels.items():
        ws[f"A{row}"] = label
    for row in (R_EBIT, R_UFCF):
        ws[f"A{row}"].font = F_BOLD

    for i, c in enumerate(YEARS):
        p = "B" if i == 0 else YEARS[i - 1]  # previous year column
        # Growth and margin used = base-case input + the selected scenario's adjustment
        _put(ws, f"{c}{R_REV_G}", f"={c}{R_GROWTH}+$J${SCEN_SELECTED}", FMT_PCT, F_NOTE)
        _put(ws, f"{c}{R_REV}", f"={p}{R_REV}*(1+{c}{R_REV_G})", FMT_MM)
        _put(ws, f"{c}{R_EBITDA_M}", f"={c}{R_MARGIN}+$K${SCEN_SELECTED}", FMT_PCT, F_NOTE)
        _put(ws, f"{c}{R_EBITDA}", f"={c}{R_REV}*{c}{R_EBITDA_M}", FMT_MM)
        _put(ws, f"{c}{R_DA_P}", f"=-{c}{R_REV}*$B${R_DA}", FMT_MM)
        _put(ws, f"{c}{R_EBIT}", f"={c}{R_EBITDA}+{c}{R_DA_P}", FMT_MM, F_BOLD)
        # Taxes on operating profit (no tax shield from interest: that is captured in WACC)
        _put(ws, f"{c}{R_TAXES}", f"=-MAX({c}{R_EBIT},0)*$B${R_TAX}", FMT_MM)
        _put(ws, f"{c}{R_NOPAT}", f"={c}{R_EBIT}+{c}{R_TAXES}", FMT_MM)
        _put(ws, f"{c}{R_ADD_DA}", f"=-{c}{R_DA_P}", FMT_MM)
        _put(ws, f"{c}{R_CAPEX_P}", f"=-{c}{R_REV}*{c}${R_CAPEX}", FMT_MM)
        # More revenue needs more working capital (inventory, receivables) -> cash outflow
        _put(ws, f"{c}{R_NWC_P}", f"=-$B${R_NWC}*({c}{R_REV}-{p}{R_REV})", FMT_MM)
        _put(ws, f"{c}{R_UFCF}", f"={c}{R_NOPAT}+{c}{R_ADD_DA}+{c}{R_CAPEX_P}+{c}{R_NWC_P}",
             FMT_MM, F_BOLD, FILL_KEY)
        _put(ws, f"{c}{R_PERIOD}", i + 1)
        _put(ws, f"{c}{R_DF}", f"=1/(1+$B${R_WACC})^{c}{R_PERIOD}", "0.000")
        _put(ws, f"{c}{R_PV}", f"={c}{R_UFCF}*{c}{R_DF}", FMT_MM)
    for c in ["A", "B"] + YEARS:
        ws[f"{c}{R_UFCF}"].border = BORDER_TOP

    # --- Valuation: two terminal value methods side by side ---
    _header(ws, R_VAL_HDR, ["Valuation", "Perpetuity Growth", "Exit Multiple"])
    ws.row_dimensions[R_VAL_HDR].height = 30
    val_labels = {
        R_SUM_PV: "Sum of PV of free cash flows", R_TV: "Terminal value (in year 5)",
        R_PV_TV: "PV of terminal value", R_EV: "Enterprise value", R_LESS_DEBT: "Less: debt",
        R_PLUS_CASH: "Plus: cash", R_EQUITY: "Equity value", R_IMPLIED: "Implied share price",
        R_UPSIDE: "Upside / (downside) vs current", R_TV_PCT: "Terminal value as % of EV",
        R_IMPL_MULT: "Implied exit EV / EBITDA", R_IMPL_G: "Implied perpetuity growth",
    }
    for row, label in val_labels.items():
        ws[f"A{row}"] = label
    for c in ("B", "C"):
        _put(ws, f"{c}{R_SUM_PV}", f"=SUM(C{R_PV}:G{R_PV})", FMT_MM)
        _put(ws, f"{c}{R_PV_TV}", f"={c}{R_TV}*$G${R_DF}", FMT_MM)
        _put(ws, f"{c}{R_EV}", f"={c}{R_SUM_PV}+{c}{R_PV_TV}", FMT_MM, F_BOLD)
        _put(ws, f"{c}{R_LESS_DEBT}", f"=-$B${R_DEBT}", FMT_MM)
        _put(ws, f"{c}{R_PLUS_CASH}", f"=$B${R_CASH}", FMT_MM)
        _put(ws, f"{c}{R_EQUITY}", f"=SUM({c}{R_EV}:{c}{R_PLUS_CASH})", FMT_MM, F_BOLD)
        _put(ws, f"{c}{R_IMPLIED}", f"={c}{R_EQUITY}/$B${R_SHARES}", FMT_PRICE, F_BOLD, FILL_KEY)
        _put(ws, f"{c}{R_UPSIDE}", f"={c}{R_IMPLIED}/$B${R_PRICE}-1", FMT_PCT)
        _put(ws, f"{c}{R_TV_PCT}", f"={c}{R_PV_TV}/{c}{R_EV}", FMT_PCT, F_NOTE)
    # Gordon growth: TV = FCF5 x (1 + g) / (WACC - g)
    _put(ws, f"B{R_TV}", f"=G{R_UFCF}*(1+B{R_TG})/(B{R_WACC}-B{R_TG})", FMT_MM)
    # Exit multiple: TV = EBITDA5 x multiple
    _put(ws, f"C{R_TV}", f"=G{R_EBITDA}*B{R_EXIT}", FMT_MM)
    # Cross-checks: what each method implies about the other
    _put(ws, f"B{R_IMPL_MULT}", f"=B{R_TV}/G{R_EBITDA}", FMT_MULT, F_NOTE)
    _put(ws, f"C{R_IMPL_G}", f"=(C{R_TV}*B{R_WACC}-G{R_UFCF})/(C{R_TV}+G{R_UFCF})", FMT_PCT, F_NOTE)
    ws[f"A{R_BLENDED}"] = "Blended DCF share price (average of both methods)"
    ws[f"A{R_BLENDED}"].font = F_BOLD
    _put(ws, f"B{R_BLENDED}", f"=AVERAGE(B{R_IMPLIED}:C{R_IMPLIED})", FMT_PRICE, F_BOLD, FILL_KEY)

    # --- Historical reference block (helps justify the assumptions) ---
    h = target.history
    years = h.get("years", [])
    if years:
        hc = ["J", "K", "L"][-len(years):]
        ws["I10"] = "Historical (for reference)"
        ws["I10"].font = F_BOLD
        for y, c in zip(years, hc):
            _put(ws, f"{c}10", f"FY{y}", font=F_BOLD).alignment = Alignment(horizontal="right")

        def ratio(key, i):
            try:
                v, r = h[key][i], h["revenue"][i]
                return v / r if v is not None and r else None
            except (KeyError, IndexError):
                return None

        rows = [("Revenue growth", R_GROWTH), ("EBITDA margin", R_MARGIN), ("D&A % revenue", R_DA),
                ("Capex % revenue", R_CAPEX), ("NWC % revenue", R_NWC), ("Tax rate", R_TAX)]
        for label, row in rows:
            ws[f"I{row}"] = label
        revs = h.get("revenue", [])
        for i, c in enumerate(hc):
            if i > 0 and revs[i] and revs[i - 1]:
                _put(ws, f"{c}{R_GROWTH}", revs[i] / revs[i - 1] - 1, FMT_PCT)
            for key, row in [("ebitda", R_MARGIN), ("da", R_DA), ("capex", R_CAPEX), ("nwc", R_NWC)]:
                v = ratio(key, i)
                if v is not None:
                    _put(ws, f"{c}{row}", v, FMT_PCT)
        taxes = h.get("tax_rate", [])
        for c, t in zip(hc[-len(taxes):] if taxes else [], taxes):
            _put(ws, f"{c}{R_TAX}", t, FMT_PCT)

    ws.column_dimensions["A"].width = 46
    for c in "BCDEFG":
        ws.column_dimensions[c].width = 14
    ws.column_dimensions["H"].width = 3
    ws.column_dimensions["I"].width = 26
    for c in "JKL":
        ws.column_dimensions[c].width = 12
    ws.freeze_panes = "B4"
    return {"ufcf": f"DCF!$C${R_UFCF}:$G${R_UFCF}"}


# ---------------------------------------------------------------------------
# Sensitivity sheet
# ---------------------------------------------------------------------------

def _write_sensitivity(wb: Workbook) -> dict:
    ws = wb.create_sheet("Sensitivity")
    _title(ws, "Sensitivity Analysis: Implied Share Price",
           "Each cell is a live formula: NPV of the DCF sheet's free cash flows at that WACC, plus the discounted terminal value. "
           "Centre cell = base case.")
    ufcf = f"DCF!$C${R_UFCF}:$G${R_UFCF}"
    bridge = f"-DCF!$B${R_DEBT}+DCF!$B${R_CASH})/DCF!$B${R_SHARES}"

    ws["A4"] = "WACC step"
    _inp(ws, "B4", 0.01, FMT_PCT)
    ws["A5"] = "Growth step"
    _inp(ws, "B5", 0.005, FMT_PCT)
    ws["A6"] = "Exit multiple step"
    _inp(ws, "B6", 1.0, FMT_MULT)

    out = {}

    def grid(top: int, title: str, col_label: str, col_center: str, col_step: str, col_fmt: str, tv_formula: str):
        _section(ws, top, title, 7)
        ws.cell(row=top + 1, column=3, value=col_label).font = F_BOLD
        ws.cell(row=top + 2, column=1, value="WACC").font = F_BOLD
        hdr = top + 2
        # Column axis (terminal growth or exit multiple)
        for j in range(5):
            c = col(3 + j)
            _put(ws, f"{c}{hdr}", f"={col_center}+({j - 2})*{col_step}", col_fmt, F_HEADER, FILL_HEADER)
        # Row axis (WACC)
        for i in range(5):
            r = hdr + 1 + i
            _put(ws, f"B{r}", f"=DCF!$B${R_WACC}+({i - 2})*$B$4", FMT_PCT, F_HEADER, FILL_HEADER)
            for j in range(5):
                c = col(3 + j)
                w, x = f"$B{r}", f"{c}${hdr}"
                _put(ws, f"{c}{r}", "=" + tv_formula.format(w=w, x=x, ufcf=ufcf, bridge=bridge), FMT_PRICE)
        rng = f"C{hdr + 1}:G{hdr + 5}"
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="F8696B",
                                                          mid_type="percentile", mid_value=50, mid_color="FFEB84",
                                                          end_type="max", end_color="63BE7B"))
        ws[f"E{hdr + 3}"].font = F_BOLD
        ws[f"E{hdr + 3}"].border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
        return f"Sensitivity!$D${hdr + 2}:$F${hdr + 4}"  # inner 3x3 (+/- one step) for the football field

    # Perpetuity growth: price = (NPV(FCFs) + TV / (1+WACC)^5 - debt + cash) / shares
    out["perp_inner"] = grid(
        8, "Perpetuity growth method: WACC vs terminal growth rate", "Terminal growth rate",
        f"DCF!$B${R_TG}", "$B$5", FMT_PCT,
        'IF({w}<={x},"NM",(NPV({w},{ufcf})+DCF!$G${uf}*(1+{x})/({w}-{x})/(1+{w})^5{bridge})'.replace(
            "{uf}", str(R_UFCF)))
    out["exit_inner"] = grid(
        17, "Exit multiple method: WACC vs exit EV / EBITDA multiple", "Exit EV / EBITDA multiple",
        f"DCF!$B${R_EXIT}", "$B$6", FMT_MULT,
        '(NPV({w},{ufcf})+DCF!$G${eb}*{x}/(1+{w})^5{bridge}'.replace("{eb}", str(R_EBITDA)))

    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 10
    for c in "CDEFG":
        ws.column_dimensions[c].width = 12
    return out


# ---------------------------------------------------------------------------
# Football field
# ---------------------------------------------------------------------------

def _write_football_field(wb: Workbook, target: CompanyData, comps_refs: dict, sens_refs: dict) -> None:
    ws = wb.create_sheet("Football Field")
    _title(ws, f"Valuation Summary (Football Field): {target.ticker}",
           "Bars show the range of implied share prices from each method. Comps = 25th to 75th percentile peer multiples; "
           "DCF = +/- one step on the sensitivity tables.")
    _header(ws, 4, ["Method", "Low", "High", "Chart: start", "Chart: bar length"])
    rows = [
        ("52-week trading range", target.week52_low, target.week52_high),
    ]
    for name, r in comps_refs["implied_rows"].items():
        rows.append((f"Comps: {name}", f"=Comps!F{r}", f"=Comps!H{r}"))
    rows += [
        ("DCF: perpetuity growth", f"=MIN({sens_refs['perp_inner']})", f"=MAX({sens_refs['perp_inner']})"),
        ("DCF: exit multiple", f"=MIN({sens_refs['exit_inner']})", f"=MAX({sens_refs['exit_inner']})"),
    ]
    r = 5
    for label, low, high in rows:
        ws[f"A{r}"] = label
        if isinstance(low, str):
            _put(ws, f"B{r}", low, FMT_PRICE, F_LINK)
            _put(ws, f"C{r}", high, FMT_PRICE, F_LINK)
        else:
            _inp(ws, f"B{r}", low, FMT_PRICE)
            _inp(ws, f"C{r}", high, FMT_PRICE)
        r += 1
    # Current price shown as a thin marker bar (+/- 0.5%)
    ws[f"A{r}"] = f'="Current price ($"&TEXT(DCF!$B${R_PRICE},"0.00")&")"'
    _put(ws, f"B{r}", f"=DCF!$B${R_PRICE}*0.995", FMT_PRICE, F_LINK)
    _put(ws, f"C{r}", f"=DCF!$B${R_PRICE}*1.005", FMT_PRICE, F_LINK)
    last = r
    # Helper columns for the chart: an invisible bar up to "Low", then a visible bar of length High - Low
    # A method with a negative or "NM" result is left off the chart (it would distort the bars)
    for rr in range(5, last + 1):
        ok = f"AND(ISNUMBER(B{rr}),ISNUMBER(C{rr}),N(B{rr})>0,N(C{rr})>0)"
        _put(ws, f"D{rr}", f"=IF({ok},MIN(B{rr},C{rr}),0)", FMT_PRICE, F_NOTE)
        _put(ws, f"E{rr}", f"=IF({ok},ABS(C{rr}-B{rr}),0)", FMT_PRICE, F_NOTE)

    chart = BarChart()
    chart.type = "bar"           # horizontal bars
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = f"{target.ticker} Valuation Football Field (implied $ per share)"
    chart.title.overlay = False  # title above the plot, not on top of the bars
    chart.y_axis.numFmt = "$#,##0"
    chart.x_axis.scaling.orientation = "maxMin"  # first method at the top
    chart.y_axis.crosses = "max"                 # ...and keep the $ axis at the bottom
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.legend = None
    data = Reference(ws, min_col=4, max_col=5, min_row=4, max_row=last)
    cats = Reference(ws, min_col=1, min_row=5, max_row=last)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    start, bar = chart.series
    start.graphicalProperties = GraphicalProperties(noFill=True)
    start.graphicalProperties.line.noFill = True
    bar.graphicalProperties = GraphicalProperties(solidFill="2F5597")
    bar.graphicalProperties.line.solidFill = "1F3864"
    marker = DataPoint(idx=last - 5)
    marker.graphicalProperties = GraphicalProperties(solidFill="C00000")
    bar.dPt.append(marker)
    chart.gapWidth = 60
    chart.height, chart.width = 9, 20
    ws.add_chart(chart, "G4")

    ws.column_dimensions["A"].width = 28
    for c in "BCDE":
        ws.column_dimensions[c].width = 12


# ---------------------------------------------------------------------------
# Summary sheet
# ---------------------------------------------------------------------------

def _write_summary(wb: Workbook, target: CompanyData, peers: list[CompanyData], comps_refs: dict,
                   skipped: list[str], warnings: list[str]) -> None:
    ws = wb.active
    ws.title = "Summary"
    _title(ws, f"{target.name} ({target.ticker}): Valuation Summary",
           f"Generated {date.today():%b %d, %Y} by comps-dcf-tool. All values link to the model sheets.")
    if target.industry:
        ws["A3"] = f"Industry: {target.industry}"
        ws["A3"].font = F_NOTE

    _header(ws, 5, ["Metric", "Value"])
    ev_r = comps_refs["implied_rows"]["EV / EBITDA"]
    rows = [
        ("DCF scenario", f'=PROPER(DCF!B{R_SCENARIO})', None),
        ("Current share price", f"=DCF!B{R_PRICE}", FMT_PRICE),
        ("Market cap ($mm)", f"=DCF!B{R_MCAP}", FMT_MM),
        ("Enterprise value ($mm)", "=Comps!H5", FMT_MM),
        ("WACC", f"=DCF!B{R_WACC}", FMT_PCT),
        ("Terminal growth rate", f"=DCF!B{R_TG}", FMT_PCT),
        ("Exit EV / EBITDA multiple", f"=DCF!B{R_EXIT}", FMT_MULT),
        (None, None, None),
        ("DCF price: perpetuity growth", f"=DCF!B{R_IMPLIED}", FMT_PRICE),
        ("   upside / (downside)", f"=DCF!B{R_UPSIDE}", FMT_PCT),
        ("DCF price: exit multiple", f"=DCF!C{R_IMPLIED}", FMT_PRICE),
        ("   upside / (downside)", f"=DCF!C{R_UPSIDE}", FMT_PCT),
        ("DCF price: blended", f"=DCF!B{R_BLENDED}", FMT_PRICE),
        (None, None, None),
        ("Comps price: EV/EBITDA median", f"=Comps!G{ev_r}", FMT_PRICE),
        ("Comps price: EV/EBITDA 25th-75th pct",
         f'=IFERROR(TEXT(Comps!F{ev_r},"$0.00")&" - "&TEXT(Comps!H{ev_r},"$0.00"),"NM")', None),
        ("Comps price: average of all medians", f"={comps_refs['avg_implied']}", FMT_PRICE),
    ]
    r = 6
    for label, formula, fmt in rows:
        if label:
            ws[f"A{r}"] = label
            c = _put(ws, f"B{r}", formula, fmt, F_LINK)
            c.alignment = Alignment(horizontal="right")
            if label.startswith(("DCF price: blended", "Comps price: EV/EBITDA median")):
                ws[f"A{r}"].font = F_BOLD
                c.fill = FILL_KEY
        r += 1

    r += 1
    ws[f"A{r}"] = "Peers used"
    ws[f"A{r}"].font = F_BOLD
    ws[f"B{r}"] = ", ".join(p.ticker for p in peers)
    if skipped:
        r += 1
        ws[f"A{r}"] = "Peers skipped (missing data)"
        ws[f"A{r}"].font = F_BOLD
        ws[f"B{r}"] = ", ".join(skipped)
    if warnings:
        r += 2
        ws[f"A{r}"] = "Things to check"
        ws[f"A{r}"].font = F_BOLD
        for w in warnings:
            r += 1
            ws[f"A{r}"] = f"- {w}"
    r += 2
    ws[f"A{r}"] = ("Educational project, not investment advice. Default assumptions are derived from historical "
                   "averages and are meant to be challenged.")
    ws[f"A{r}"].font = F_NOTE
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 22


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def create_workbook(target: CompanyData, peers: list[CompanyData], assumptions: DCFAssumptions,
                    skipped: list[str] | None = None, warnings: list[str] | None = None) -> Workbook:
    """Build the full valuation workbook in memory."""
    wb = Workbook()
    comps_refs = _write_comps(wb, target, peers)
    _write_dcf(wb, target, assumptions, comps_refs)
    sens_refs = _write_sensitivity(wb)
    _write_football_field(wb, target, comps_refs, sens_refs)
    _write_summary(wb, target, peers, comps_refs, skipped or [], warnings or [])
    wb.calculation.fullCalcOnLoad = True  # make Excel compute every formula on open
    return wb


def build_workbook(target: CompanyData, peers: list[CompanyData], assumptions: DCFAssumptions,
                   out_path: str | Path, skipped: list[str] | None = None,
                   warnings: list[str] | None = None) -> Path:
    """Write the full valuation workbook to disk and return its path."""
    wb = create_workbook(target, peers, assumptions, skipped, warnings)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path
