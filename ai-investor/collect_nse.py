"""Run from a daily scheduler after the NSE final report is published."""

import argparse
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import nse_daily
from investo_data import IST
from stock_signals import expected_close_session


def main():
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-sqlite", action="store_true", help="Collect into the local dashboard database.")
    parser.add_argument("--backfill-days", type=int, default=1, help="Check missing weekdays in the last 1–31 calendar days.")
    args = parser.parse_args()
    if not 1 <= args.backfill_days <= 31:
        parser.error("--backfill-days must be between 1 and 31")
    if args.local_sqlite:
        if os.getenv("RENDER", "").lower() == "true" or os.getenv("GITHUB_ACTIONS") == "true":
            parser.error("--local-sqlite is for personal collection on your computer.")
        os.environ.pop("INVESTO_PRICES_DATABASE_URL", None)
    elif not nse_daily.enabled():
        raise SystemExit("Enable the exchange provider and configure its display rights on the collector.")
    now = datetime.now(IST)
    expected = expected_close_session(now)
    if args.backfill_days > 1:
        nse_daily.backfill(date.fromisoformat(expected), args.backfill_days)
    else:
        nse_daily.refresh(date.fromisoformat(expected))
    latest = nse_daily.latest_session()
    logging.info("NSE expected session=%s latest saved session=%s", expected, latest)
    if latest != expected:
        raise SystemExit("Expected report unavailable. Check for an exchange holiday or retry later.")


if __name__ == "__main__":
    main()
