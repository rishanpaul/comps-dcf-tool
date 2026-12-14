"""Command-line entry point.

Example:
    python main.py --ticker WEN --peers MCD,QSR,YUM,JACK,DPZ
"""

from __future__ import annotations

import argparse
import logging
import sys

from comps_dcf.data import MissingDataError
from comps_dcf.excel_writer import build_workbook
from comps_dcf.valuation import ValuationResult, run_valuation


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build a comps + DCF valuation workbook for a public company.")
    p.add_argument("--ticker", required=True, help="Target company ticker, e.g. WEN")
    p.add_argument("--peers", required=True, help="Comma-separated peer tickers, e.g. MCD,QSR,YUM")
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


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="WARNING: %(message)s")
    args = parse_args(argv)
    ticker = args.ticker.strip().upper()
    peers = [p.strip().upper() for p in args.peers.split(",") if p.strip()]

    try:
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
