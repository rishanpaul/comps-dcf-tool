"""Command-line entry point.

Example:
    python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ
"""

from __future__ import annotations

import argparse
import logging
import sys

from comps_dcf.data import MissingDataError, get_company
from comps_dcf.excel_writer import build_workbook
from comps_dcf.peers import suggest_peers
from comps_dcf.valuation import ValuationResult, run_valuation


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build a comps + DCF valuation workbook for a public company.")
    p.add_argument("--ticker", required=True, help="Target company ticker, e.g. WEN")
    p.add_argument("--peers", help="Comma-separated peer tickers, e.g. MCD,QSR,YUM. "
                                   "Omit to get automatic suggestions from the same industry.")
    p.add_argument("--yes", action="store_true", help="Accept suggested peers without asking")
    p.add_argument("--scenario", choices=["bear", "base", "bull"], default="base",
                   help="Shift growth and margins (see config.SCENARIOS); also switchable in Excel")
    p.add_argument("--output", help="Output .xlsx path (default: output/<TICKER>_valuation.xlsx)")
    p.add_argument("--refresh", action="store_true", help="Ignore the local cache and re-download data")
    return p.parse_args(argv)


def _fmt(x: float | None, kind: str = "price") -> str:
    if x is None:
        return "NM"
    return {"price": f"${x:,.2f}", "mult": f"{x:.1f}x", "pct": f"{x:.1%}"}[kind]


def print_summary(r: ValuationResult, path) -> None:
    t, a = r.target, r.assumptions
    print(f"\n{t.name} ({t.ticker})  |  current price {_fmt(t.price)}")
    print(f"Peers used: {', '.join(p.ticker for p in r.peers) or 'none'}")
    print("\nPeer multiples (median, 25th-75th pct) -> implied price range")
    for name, s in r.stats.items():
        imp = r.implied[name]
        print(f"  {name:<11} {_fmt(s['median'], 'mult'):>7}  ({_fmt(s['p25'], 'mult')} - {_fmt(s['p75'], 'mult')})"
              f"  ->  {_fmt(imp['low'])} - {_fmt(imp['high'])}")
    print(f"\nDCF, {a.scenario} case  (WACC {_fmt(r.wacc, 'pct')}, terminal growth {_fmt(a.terminal_growth, 'pct')}, "
          f"exit multiple {_fmt(a.exit_multiple, 'mult')})")
    for label, price in [("Perpetuity growth", r.price_perpetuity), ("Exit multiple", r.price_exit)]:
        print(f"  {label:<18} {_fmt(price):>10}   ({price / t.price - 1:+.1%} vs current)")
    if r.warnings:
        print("\nThings to check:")
        for w in r.warnings:
            print(f"  - {w}")
    print(f"\nWorkbook saved to {path}\n")


def _split(text: str) -> list[str]:
    return [p.strip().upper() for p in text.replace(" ", ",").split(",") if p.strip()]


def choose_peers(ticker: str, auto_accept: bool, ask=input) -> list[str]:
    """Suggest peers from the target's industry and let the user confirm or edit them."""
    target = get_company(ticker)
    print(f"Finding peers for {target.name} ({target.ticker})...")
    industry, suggestions = suggest_peers(target)
    if not suggestions:
        print(f"No automatic suggestions available (industry: {industry or 'unknown'}).")
        return _split(ask("Enter peer tickers, comma-separated: "))
    print(f"\nSuggested peers from Yahoo's '{industry}' industry (most similar business description first):")
    for t, name in suggestions:
        print(f"  {t:<6} {name}")
    tickers = [t for t, _ in suggestions]
    if auto_accept:
        return tickers
    answer = ask("\nUse these peers? [Y]es / type your own list (e.g. MCD,QSR): ").strip()
    if answer.lower() in ("", "y", "yes"):
        return tickers
    if answer.lower() in ("n", "no"):
        return _split(ask("Enter peer tickers, comma-separated: "))
    return _split(answer)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="WARNING: %(message)s")
    args = parse_args(argv)
    ticker = args.ticker.strip().upper()

    try:
        peers = _split(args.peers) if args.peers else choose_peers(ticker, args.yes)
        if not peers:
            print("ERROR: no peers given.", file=sys.stderr)
            return 1
        result = run_valuation(ticker, peers, refresh=args.refresh, scenario=args.scenario)
    except MissingDataError as exc:
        print(f"ERROR: cannot value target. {exc}", file=sys.stderr)
        return 1

    out = args.output or f"output/{ticker}_valuation.xlsx"
    path = build_workbook(result.target, result.peers, result.assumptions, out,
                          skipped=result.skipped, warnings=result.warnings)
    print_summary(result, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
