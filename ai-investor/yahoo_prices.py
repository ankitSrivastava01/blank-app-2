"""Yahoo Finance quotes and completed daily sessions for Indian equities."""

import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import investo_data
import investo_store
from market_data import number, yahoo_session
from penny_company import local_preview_enabled
from stock_recovery import price_patterns


SNAPSHOT = "yahoo:nifty50:recovery:v1"


def enabled():
    return local_preview_enabled() or bool(os.getenv("INVESTO_PENNY_YAHOO_APPROVED", "").strip())


def previous_weekday(session):
    day = date.fromisoformat(session) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def chart_for(ticker, period, interval):
    response = yahoo_session().get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='')}",
        params={"range": period, "interval": interval}, timeout=8)
    response.raise_for_status()
    chart = response.json()["chart"]["result"][0]
    if chart["meta"]["symbol"] != ticker or chart["meta"]["currency"] != "INR":
        raise ValueError("Unexpected Yahoo symbol or currency")
    return chart


def listings():
    members = {row["symbol"]: row for row in investo_data.nifty_members()["data"] or []}
    if len(members) != 50:
        return []
    nse = {row["symbol"]: row for row in investo_data.directory("NSE")[1] if row["isin"]}
    bse = {row["isin"]: row for row in investo_data.directory("BSE")[1] if row["isin"]}
    rows = []
    for symbol, member in members.items():
        primary = nse.get(symbol)
        if primary:
            for listing in (primary, bse.get(primary["isin"])):
                if listing:
                    rows.append({**listing, "sector": member["sector"], "series": "Equity"})
    return rows


def daily_prices(listing, expected):
    ticker = listing["alias"] or listing["ticker"]
    key = f"yahoo:daily:v1:{ticker}"
    saved, _ = investo_store.snapshot(key)
    if saved and max(saved) == expected.isoformat():
        return saved
    try:
        chart = chart_for(ticker, "2y", "1d")
        indicators = chart["indicators"]
        raw = indicators["quote"][0]
        prices = {}
        for stamp, close, adjusted, volume in zip(chart["timestamp"], raw["close"],
                indicators["adjclose"][0]["adjclose"], raw["volume"], strict=True):
            day = datetime.fromtimestamp(stamp, investo_data.IST).date()
            close, adjusted, volume = map(number, (close, adjusted, volume))
            if day <= expected and all(v and v > 0 for v in (close, adjusted, volume)):
                prices[day.isoformat()] = (close, adjusted, volume)
        if prices and (not saved or max(prices) > max(saved)):
            investo_store.snapshot(key, prices)
        return prices
    except Exception as exc:
        logging.getLogger(__name__).info("Yahoo history unavailable for %s (%s)", ticker, type(exc).__name__)
        return {day: values for day, values in (saved or {}).items() if day <= expected.isoformat()}


def build_report(histories, expected, directions):
    counts = Counter(day for _, prices in histories for day in prices)
    # Ignore isolated bars and incomplete releases. Use one common previous session.
    sessions = sorted(day for day, count in counts.items() if count >= 0.8 * len(histories))
    if len(sessions) < 2:
        return None
    previous, session = sessions[-2:]
    coverage = {venue: dict(traded=0, covered=0, matches=0) for venue in ("NSE", "BSE")}
    rows = []
    for listing, prices in histories:
        group = coverage[listing["exchange"]]
        if session not in prices:
            continue
        group["traded"] += 1
        if previous not in prices:
            continue
        close, _, volume = prices[session]
        series = {day: values[1] for day, values in prices.items() if day <= session}
        metrics = price_patterns({"session": session, "recent_adjusted_closes": series}, expected, cached_close=True)
        if not metrics or not directions.keys() <= metrics["returns"].keys():
            continue
        group["covered"] += 1
        returns = {key: metrics["returns"][key] for key in directions}
        if all(returns[key] * sign > 0 for key, sign in directions.items()):
            group["matches"] += 1
            rows.append(dict(listing, **returns, close=close, volume=volume, session=session))
    # A valid close can still lack a year's history. Exclude that listing,
    # and report the actual denominator instead of discarding the entire session.
    if not any(c["covered"] for c in coverage.values()):
        return None
    rows.sort(key=lambda row: (-row["1m"], -row["1d"], row["exchange"], row["symbol"]))
    return dict(session=session, rows=rows, coverage=coverage, source="Yahoo Finance",
                updated=datetime.now(timezone.utc).isoformat())


def refresh(expected):
    from stock_signals import RECOVERY_DIRECTIONS, read_saved_screen

    universe = listings()
    if sum(row["exchange"] == "NSE" for row in universe) < 45:
        return
    with ThreadPoolExecutor(max_workers=2) as pool:
        histories = list(zip(universe, pool.map(lambda row: daily_prices(row, expected), universe)))
    report = build_report(histories, expected, RECOVERY_DIRECTIONS)
    if not report:
        logging.getLogger(__name__).warning("Yahoo coverage incomplete. %s of %s listings have the expected close.",
                                            sum(expected.isoformat() in prices for _, prices in histories), len(histories))
        return
    previous, _ = investo_store.snapshot(SNAPSHOT)
    if not previous or report["session"] > previous["session"]:
        investo_store.snapshot(SNAPSHOT, report)
        read_saved_screen.clear(SNAPSHOT)
