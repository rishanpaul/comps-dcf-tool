# comps-dcf-tool

Values a public company two ways: **comparable company analysis** and a **discounted cash flow (DCF)** model. The results go to a formatted Excel workbook built with **live formulas**, and there's also a **Streamlit web app**.

```bash
python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ
```

One command pulls financials from Yahoo Finance and writes `output/WEN_valuation.xlsx`:

| Sheet | What's on it |
|---|---|
| **Summary** | Current price, DCF and comps implied prices, upside/downside, and automatic "things to check" warnings |
| **Comps** | Market cap, EV, revenue, EBITDA, net income, EV/Revenue, EV/EBITDA and P/E for the target and each peer; mean / median / quartiles; implied share price range |
| **DCF** | Input section (scenario, growth, margins, D&A, capex, NWC, tax, full WACC build), 5-year unlevered free cash flow, terminal value by perpetuity growth *and* exit multiple, implied share price |
| **Sensitivity** | Implied share price across WACC × terminal growth, and WACC × exit multiple |
| **Football Field** | Chart comparing the 52-week range, each comps method, both DCF methods and the current price |

Every calculated cell is an Excel formula. Change any blue input, or flip the **bear / base / bull** dropdown, and the projection, sensitivity tables, chart and summary all recalculate.

## Screenshots

**Web app.** Type a ticker, get peer suggestions, pick a scenario, then download the Excel model.

![Streamlit app](docs/app_overview.png)

<details>
<summary>More app screenshots (comps table, sensitivity)</summary>

![Comps tab](docs/app_comps.png)
![Sensitivity tab](docs/app_sensitivity.png)
</details>

**Excel output.** The DCF sheet: inputs in blue on yellow, everything else is a formula.

![DCF sheet](docs/wen_dcf.png)

<details>
<summary>More Excel screenshots (comps, sensitivity, football field, summary)</summary>

![Comps sheet](docs/wen_comps.png)
![Sensitivity sheet](docs/wen_sensitivity.png)
![Football field](docs/wen_football_field.png)
![Summary sheet](docs/wen_summary.png)
</details>

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/<your-username>/comps-dcf-tool.git
cd comps-dcf-tool
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

## Usage

### Command line

```bash
# Choose the peers yourself
python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ

# Let the tool suggest 5 peers from the same industry, then confirm or edit them
python main.py --ticker LTH

# Bear / base / bull case (also switchable later inside Excel)
python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ --scenario bear

# Other options
python main.py --ticker WEN --peers MCD,QSR --refresh            # ignore the 24h cache
python main.py --ticker LTH --yes --output output/lth_auto.xlsx  # accept suggestions without asking
```

Example of the peer prompt:

```
Suggested peers from Yahoo's 'Leisure' industry (most similar business description first):
  OSW    OneSpaWorld Holdings Limited
  XPOF   Xponential Fitness, Inc.
  PLNT   Planet Fitness, Inc.
  ESCA   Escalade, Incorporated
  AS     Amer Sports, Inc.

Use these peers? [Y]es / type your own list (e.g. MCD,QSR): PLNT,XPOF,LUCK,MTN,FUN
```

### Web app

```bash
streamlit run app.py
```

This opens a browser tab with the comps table, DCF output, sensitivity tables, an interactive football field, and a button to download the Excel model.

### Behaviour worth knowing
- **Caching:** data is cached in `.cache/` for 24 hours, so repeat runs take about a second.
- **Missing data:** if a peer lacks price, shares or revenue (or the ticker doesn't exist), the tool prints a warning and skips it rather than crashing. If the *target* lacks data, it stops with a clear message.
- **Sanity checks:** these run on every valuation and appear on the Summary sheet. Examples: terminal value is most of EV, WACC is close to terminal growth, the exit multiple is far from the company's own multiple, year-5 FCF is negative.

## Methodology

### Data
- **LTM (last twelve months):** revenue, EBITDA and net income are the sum of the last four reported quarters.
- **Normalized figures:** EBITDA and net income exclude one-off items. Without this, YUM's P/E would have looked artificially cheap because of a $1.7B one-time gain.
- **Debt excludes lease liabilities.** Under US GAAP, operating lease cost is already deducted *before* EBITDA, so also counting leases as debt would double count rent. This matters for restaurants and gyms, which lease most of their locations.

### Comparable companies
1. **Enterprise value** = market cap + debt − cash: the price of the whole business, owed to both shareholders and lenders.
2. **Multiples.**
   - EV/Revenue and EV/EBITDA pair EV with metrics that belong to all capital providers.
   - P/E pairs equity value with net income, which belongs only to shareholders.
   - A multiple with a negative denominator is shown as *NM* (not meaningful) and left out of the statistics.
3. **Implied price.** Apply the peers' 25th-percentile, median and 75th-percentile multiples to the target's own metric. For EV multiples, bridge back to equity (− debt + cash) and divide by shares outstanding. The quartiles use the same maths as Excel's `QUARTILE`, and a test checks they match.

### DCF
1. **Default assumptions**, all derived from the company's own data and all meant to be overwritten:
   - *Revenue growth* starts at the 3-year historical CAGR (capped between −5% and 20%) and fades to 3% by year 5, because fast growth rarely lasts.
   - *EBITDA margin* is held at today's LTM margin. An older average would overstate profits for a company whose margins are shrinking.
   - *Capex* fades from its historical % of revenue to D&A by year 5. A fast-growing company (e.g. Life Time building new clubs) spends heavily on growth, but in a steady state it only replaces what wears out.
   - *D&A, net working capital and tax rate* use historical averages.
2. **Unlevered free cash flow** = EBIT × (1 − tax) + D&A − capex − increase in NWC. This is the cash available to *all* capital providers, before interest.
3. **WACC** = E/(D+E) × cost of equity + D/(D+E) × cost of debt × (1 − tax), using market-value weights.
   - *Cost of equity* uses CAPM: risk-free + β × equity risk premium. **β is the Blume-adjusted median of the target's and peers' betas.** A single stock's regression beta is noisy (Yahoo shows 0.27 for Wendy's). The Blume adjustment (⅔ × raw + ⅓ × 1.0) reflects that betas drift toward 1 over time.
   - *Cost of debt* is interest expense / debt, but never below risk-free + 1.75%, because old fixed-rate debt understates what the company would pay to borrow today.
4. **Terminal value**, two ways:
   - *Perpetuity growth:* TV = FCF₅ × (1 + g) / (WACC − g).
   - *Exit multiple:* TV = EBITDA₅ × peer median EV/EBITDA.
   - Each method also shows what it implies about the other (implied exit multiple, implied perpetuity growth) as a cross-check.
5. **Equity value.** Discount the FCFs and TV at WACC (end-of-year convention) to get enterprise value. Then − debt + cash = equity value, and ÷ shares = implied share price.
6. **Scenarios.** Bear/bull add −/+2% to revenue growth and −/+1.5% to EBITDA margin every year. The adjustments are inputs on the DCF sheet and in [`config.py`](comps_dcf/config.py).

### Peer suggestions
Bankers pick comps by business model first, size second. The tool approximates this in three steps:
1. Take every company Yahoo lists in the target's industry.
2. Compare each company's business description with the target's using **cosine similarity on word counts**.
3. Suggest the 5 most similar companies.

Yahoo's industries are coarse ("Leisure" mixes gyms with toy makers), so suggestions are always shown for confirmation.

Market-wide assumptions (risk-free rate 4.25%, ERP 5.5%, terminal growth 2.5%) are in [`comps_dcf/config.py`](comps_dcf/config.py). Update them for current conditions.

## Worked examples: what the numbers say

Results as of December 2026. Default assumptions, base case.

**Wendy's (WEN) at $9.59, vs MCD, QSR, YUM, JACK, DPZ**

| Method | Implied price |
|---|---|
| Comps: P/E (25th–75th pct) | $9.67 – $11.73 |
| Comps: EV/EBITDA (25th–75th pct) | $20.79 – $26.42 |
| DCF (perpetuity / exit multiple) | $22.37 / $24.27 |

*Interpretation.* P/E brackets the market price, but the EV-based methods say ~2.5× higher. That gap is the story:
- **Wendy's trades at 9.0x EV/EBITDA vs a 15.6x peer median.** The market is pricing in declining sales.
- **About 60% of Wendy's capital is debt.** So any premium on enterprise value is magnified in the equity value.
- **The DCF uses a 5.8% WACC from CAPM.** The sensitivity table shows the market price ($9.59) is what you get with a ~7.8% WACC at the same 2.5% terminal growth ($9.61).

The model isn't saying "buy". It's showing that the market prices Wendy's as riskier than CAPM and its peers suggest.

**Life Time (LTH) at $45.18, vs PLNT, XPOF, LUCK, MTN, FUN**

| Method | Implied price |
|---|---|
| Comps: EV/EBITDA (25th–75th pct) | $26.66 – $34.63 |
| Comps: P/E (25th–75th pct) | $36.95 – $50.34 |
| DCF (perpetuity / exit multiple) | $30.94 / $38.46 |

*Interpretation.* Life Time trades at 13.1x EV/EBITDA vs ~10x for its peers. The market is paying a premium for its unit growth (revenue +14–18% a year), which a 5-year DCF fading to 3% growth doesn't capture.

## Tests

```bash
pytest
```

24 offline tests use fake companies. They cover:
- the EV bridge, the multiples and Excel-matching quartiles
- the UFCF and WACC formulas, the capex fade, the Blume beta, and scenario ordering
- missing-data skipping and the cache
- peer ranking and the confirm/override prompt
- that the workbook really contains formulas and the scenario dropdown

I also checked the workbook outside pytest by recalculating it in Excel: no formula errors, and every key output matches the Python engine.

## Project structure

```
main.py                      command-line entry point (peer prompt, scenario flag)
app.py                       Streamlit web app
comps_dcf/
  config.py                  market assumptions, scenario adjustments
  data.py                    yfinance download, CompanyData record, JSON cache, missing-data handling
  peers.py                   industry peer suggestions (cosine similarity on business descriptions)
  comps.py                   multiples, peer statistics, implied prices
  dcf.py                     default assumptions, projection, WACC, terminal value, sensitivities
  valuation.py               runs the full pipeline; football field ranges; sanity-check warnings
  excel_writer.py            builds the formatted workbook with live formulas and the chart
scripts/                     regenerate README screenshots (needs Excel + Chrome; see requirements-dev.txt)
tests/                       pytest suite (offline)
```

## How I'd improve this

- **Better data.** Pull financials straight from SEC filings (the XBRL "company facts" API) instead of Yahoo. That would give audited numbers, diluted share counts, and proper handling of minority interest and preferred stock in the EV bridge.
- **Analyst forecasts.** Seed the revenue and margin assumptions with consensus estimates rather than fading historical trends, and compare comps on forward (NTM) multiples as well as LTM.
- **Re-levered betas.** Unlever each peer's beta, take the median asset beta, and re-lever it at the target's capital structure. That's more rigorous than a median of levered betas, especially for companies as indebted as Wendy's.
- **Mid-year discounting and stub periods**, so a valuation done mid-year doesn't treat the full first year of cash flow as a year away.
- **Lease-adjusted view.** An optional EBITDAR / lease-inclusive EV mode, which is more comparable across restaurants and gyms that own vs lease their locations.
- **Smarter peer selection.** Use text embeddings and financial-profile clustering (margins, growth, size, franchise mix) instead of word counts within one Yahoo industry.
- **Backtesting.** Value a set of companies at past dates and check whether the implied upside predicted subsequent returns, to measure whether the model has any signal.
- **Deployment.** Host the Streamlit app publicly and add CI (GitHub Actions) to run the tests on every push.

## Limitations

- Yahoo Finance data is free but imperfect: always spot-check key figures against the 10-K.
- Foreign listings that report in another currency aren't converted, so stick to US-listed peers.
- Book values of debt are used in the WACC weights; minority interest and preferred stock are ignored.

*Educational project, not investment advice.*
