# comps-dcf-tool

A Python tool that values a public company two ways, **comparable company analysis** and a **discounted cash flow (DCF)** model, then exports everything to a formatted Excel workbook with **live formulas**.

```bash
python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ
```

One command pulls the financials from Yahoo Finance and produces `output/WEN_valuation.xlsx`:

| Sheet | What's on it |
|---|---|
| **Summary** | Current price, DCF and comps implied prices, upside/downside, and automatic "things to check" warnings |
| **Comps** | Market cap, EV, revenue, EBITDA, net income, EV/Revenue, EV/EBITDA, P/E for the target and each peer; mean / median / quartiles; implied share price range |
| **DCF** | Input section (growth, margins, D&A, capex, NWC, tax, WACC build), 5-year unlevered free cash flow projection, terminal value by both perpetuity growth and exit multiple, implied share price |
| **Sensitivity** | Implied share price across WACC vs terminal growth, and WACC vs exit multiple |
| **Football Field** | Bar chart comparing the 52-week range, each comps method, both DCF methods, and the current price |

Every calculated cell is an Excel formula. Change any blue input on the DCF sheet and the projection, sensitivity tables, chart and summary all update.

![Excel output screenshot](docs/screenshot_excel.png)
*(screenshot placeholder)*

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/<your-username>/comps-dcf-tool.git
cd comps-dcf-tool
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

## Run

```bash
python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ
python main.py --ticker LTH --peers PLNT,XPOF,MTN,LUCK,FUN --output output/lth.xlsx
python main.py --ticker WEN --peers MCD,QSR --refresh      # ignore the cache and re-download
```

- Data is cached in `.cache/` for 24 hours, so repeat runs are instant.
- If a peer is missing key data (price, shares or revenue), the tool prints a warning and skips it rather than crashing.

## Tests

```bash
pytest
```

The tests use fake companies, so they run offline. They check the EV bridge, the multiples, the quartile maths (it must match Excel), the UFCF and WACC formulas, the missing-data handling, the cache, and that the workbook really contains formulas.

## Methodology

### Comparable companies
1. **Enterprise value** = market cap + debt − cash. EV is the price of the whole business, owed to both shareholders and lenders. Debt here **excludes lease liabilities**. Under US GAAP, operating lease cost is already subtracted before EBITDA, so counting leases as debt as well would double count rent. This matters for restaurants and gyms, which lease most of their locations.
2. **Multiples.** EV/Revenue and EV/EBITDA pair EV with metrics that belong to all capital providers. P/E pairs equity value with net income, which belongs only to shareholders. Multiples with a negative denominator are shown as *NM* (not meaningful) and left out of the statistics.
3. **Implied price.** The tool applies the peer 25th-percentile, median and 75th-percentile multiple to the target's own metric. EV-based results are bridged back to equity (− debt + cash) and divided by shares outstanding.

### DCF
1. **Assumptions.** Defaults come from the company's own last 3 fiscal years. Revenue growth starts at the historical CAGR (capped between −5% and 20%) and fades to 3% by year 5. EBITDA margin, D&A, capex and NWC (as a % of revenue) and the tax rate use historical averages. They're starting points, meant to be overwritten.
2. **Unlevered free cash flow** = EBIT × (1 − tax) + D&A − capex − increase in NWC. This is the cash available to *all* capital providers, before interest payments.
3. **WACC** = E/(D+E) × cost of equity + D/(D+E) × cost of debt × (1 − tax), using market-value weights.
   - Cost of equity uses CAPM: risk-free rate + beta × equity risk premium.
   - Cost of debt is interest expense / debt, multiplied by (1 − tax) because interest is tax deductible.
4. **Terminal value**, two ways:
   - *Perpetuity growth (Gordon growth):* TV = FCF₅ × (1 + g) / (WACC − g)
   - *Exit multiple:* TV = EBITDA₅ × peer median EV/EBITDA

   The sheet also shows what each method implies about the other (implied exit multiple, implied perpetuity growth) as a sanity check.
5. **Discounting.** The FCFs and the TV are discounted at WACC to give enterprise value, then: − debt + cash = equity value, ÷ shares = implied share price. The model uses end-of-year discounting for simplicity.

Market assumptions (risk-free rate 4.25%, equity risk premium 5.5%, terminal growth 2.5%) are in [`comps_dcf/config.py`](comps_dcf/config.py). Update them for current market conditions.

## Project structure

```
main.py                    command-line entry point
comps_dcf/
  config.py                market assumptions (risk-free rate, ERP, terminal growth)
  data.py                  yfinance download, CompanyData record, JSON cache, missing-data handling
  comps.py                 multiples, peer statistics, implied prices
  dcf.py                   default assumptions, projection, WACC, terminal value, sensitivities
  valuation.py             runs the full pipeline and the sanity-check warnings
  excel_writer.py          builds the formatted workbook with live formulas and the chart
tests/                     pytest suite (offline)
```

## Limitations

- Yahoo Finance data is free but imperfect: always spot-check key figures against the 10-K.
- LTM figures from Yahoo are used for comps; the DCF starts from the last full fiscal year.
- Book values of debt are used in the WACC weights; minority interest and preferred stock are ignored.

*Educational project, not investment advice.*
