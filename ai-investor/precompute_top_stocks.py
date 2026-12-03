"""Precompute Top Stocks rankings and write one complete SQLite snapshot."""

import argparse
import os
import sys
from pathlib import Path
from time import sleep

sys.path.append(str(Path(__file__).resolve().parents[1]))

import investo_data
import penny_data
from stock_signals import cached_universe, precompute_screens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-only", action="store_true", help="Use existing SQLite data without fetching feeds.")
    parser.add_argument("--watch", action="store_true", help="Repeat at INVESTO_TOP_REFRESH_HOURS, default 24.")
    args = parser.parse_args()
    try:
        hours = int(os.getenv("INVESTO_TOP_REFRESH_HOURS", "24")) if args.watch else 0
        config = None if args.cached_only else penny_data.provider()
    except ValueError as exc:
        parser.error(str(exc))
    config = config if config and config[0] == "licensed" else None
    if args.watch and hours <= 0:
        parser.error("Set a positive whole-hour interval for --watch.")

    while True:
        universe = investo_data.nifty_members() if config else cached_universe()
        if config or (universe and universe["data"]):
            universe = universe or {"data": []}
            payload = precompute_screens(universe, config)
            for mode, report in payload["screens"].items():
                counts = ", ".join(f"{label.replace('−', '-')}={len(symbols)}" for label, symbols in report["rankings"].items())
                covered = (sum(group["covered"] for group in report["coverage"].values())
                           if mode == "Price rebounds" else len(report["records"]))
                print(f"{mode}: {covered} covered; {counts}", flush=True)
        elif not args.watch:
            parser.error("No verified NIFTY 50 constituent list is available.")
        else:
            print("No verified NIFTY 50 constituent list is available. Saved results were retained.", flush=True)
        if not args.watch:
            return
        sleep(hours * 3600)


if __name__ == "__main__":
    main()
