"""Run from a daily scheduler after the NSE final report is published."""

import logging
import sys
from datetime import datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import nse_daily
from investo_data import IST
from stock_signals import expected_close_session


def main():
    logging.basicConfig(level=logging.INFO)
    if not nse_daily.enabled():
        raise SystemExit("Enable the exchange provider and configure its display rights on the collector.")
    now = datetime.now(IST)
    expected = expected_close_session(now)
    if expected != now.date().isoformat():
        logging.info("No new weekday closing report due yet.")
        return
    nse_daily.refresh(now.date())
    latest = nse_daily.latest_session()
    logging.info("NSE expected session=%s latest saved session=%s", expected, latest)
    if latest != expected:
        raise SystemExit("Expected report unavailable. Check for an exchange holiday or retry later.")


if __name__ == "__main__":
    main()
