"""Precompute US price growth and recovery rankings from finalized daily bars."""

import argparse
import os
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

sys.path.append(str(Path(__file__).resolve().parents[1]))

from investo_store import snapshot
from penny_company import local_preview_enabled
from stock_signals import price_sector_rows, read_saved_screen


RESEARCH_KEY = "us-price-growth:research:v1"
LICENSED_KEY = "us-price-growth:licensed:v1"
EASTERN = ZoneInfo("America/New_York")
RECOVERY = {"1y": -1, "6m": -1, "1m": 1}
PERIODS = {
    "1d": ("1 trading day", None),
    "1w": ("1 week", pd.DateOffset(weeks=1)),
    "1m": ("1 month", pd.DateOffset(months=1)),
    "3m": ("3 months", pd.DateOffset(months=3)),
    "6m": ("6 months", pd.DateOffset(months=6)),
    "1y": ("1 year", pd.DateOffset(years=1)),
    **{f"{years}y": (f"{years} years", pd.DateOffset(years=years)) for years in range(2, 6)},
}


def ticker_key(value):
    return value.strip().upper().replace(".", "-")


def latest_complete_day(now=None):
    eastern = now.astimezone(EASTERN) if now is not None else datetime.now(EASTERN)
    day = pd.Timestamp(eastern.date())
    if eastern.hour < 16:
        day -= pd.Timedelta(days=1)
    return pd.offsets.BDay().rollback(day)


def load_prices(paths, basis):
    sources = []
    for path in paths:
        frame = pd.read_parquet(path)
        if "symbol" in frame:
            frame = frame.rename(columns={"symbol": "ticker"})
        if basis == "split":
            frame["adj_close"] = frame["close"]
        volume = pd.to_numeric(frame["volume"], errors="coerce") if "volume" in frame else None
        if volume is not None:
            volume = volume.where(volume.between(0, float("inf"), inclusive="left"))
        sources.append(frame[["date", "ticker", "close", "adj_close"]].assign(volume=volume))
    prices = pd.concat(sources, ignore_index=True)
    prices["date"] = pd.to_datetime(prices["date"], errors="coerce").dt.normalize()
    prices["ticker"] = prices["ticker"].str.strip().str.upper().str.replace(".", "-", regex=False)
    valid = (prices["close"].between(0, float("inf"), inclusive="neither")
             & prices["adj_close"].between(0, float("inf"), inclusive="neither")
             & prices["date"].le(latest_complete_day())
             & prices["ticker"].str.fullmatch(r"[A-Z][A-Z0-9-]{0,15}", na=False)
             & ~prices["ticker"].str.endswith("-DELISTED", na=False))
    prices = prices.loc[valid].sort_values("volume", na_position="first").drop_duplicates(
        ["date", "ticker", "close", "adj_close"], keep="last")
    if prices.duplicated(["date", "ticker"]).any():
        raise ValueError("Conflicting bars for the same ticker and session.")
    return prices.sort_values("date")


def calculate_growth(prices, directory, session=None):
    prices = prices[prices["ticker"].isin(directory)]
    sessions = prices.groupby("date").size()
    if sessions.empty:
        raise ValueError("No completed price bars match the US company directory.")
    # Select a broad session when the source has started publishing a partial daily batch.
    counts = (sessions.loc[:session] if session is not None else sessions).tail(10)
    broad = counts[counts >= counts.max() * 0.9]
    selected = session if session is not None else broad.index[-1]
    latest = prices.loc[prices["date"].eq(selected)].set_index("ticker")
    if latest.empty:
        raise ValueError("The requested US session is missing from these files.")
    earlier = broad[broad.index < selected]
    previous_session = earlier.index[-1] if len(earlier) else None
    if previous_session is not None and selected - previous_session > pd.Timedelta(days=7):
        previous_session = None
    stocks = {ticker: directory[ticker] | {"price": float(close), "returns": {}, "anchors": {}}
              for ticker, close in latest["close"].items()}
    if "volume" in latest:
        for ticker, volume in latest["volume"].dropna().items():
            stocks[ticker]["volume"] = int(volume)
    for key, (_, offset) in PERIODS.items():
        target = selected - offset if offset is not None else previous_session
        if target is None:
            continue
        earliest = target - pd.Timedelta(days=7) if offset is not None else target
        anchors = prices.loc[prices["date"].between(earliest, target)].drop_duplicates("ticker", keep="last")
        for anchor in anchors.itertuples(index=False):
            if anchor.ticker in stocks:
                close = latest.at[anchor.ticker, "adj_close"]
                stocks[anchor.ticker]["returns"][key] = float(100 * (close / anchor.adj_close - 1))
                stocks[anchor.ticker]["anchors"][key] = anchor.date.date().isoformat()
    covered = [ticker for ticker, row in stocks.items() if RECOVERY.keys() <= row["returns"].keys()]
    matches = [ticker for ticker in covered if all(stocks[ticker]["returns"][key] * sign > 0
                                                     for key, sign in RECOVERY.items())]
    matches.sort(key=lambda ticker: (-stocks[ticker]["returns"]["1m"], ticker))
    return {"session": selected.date().isoformat(), "last_file_session": sessions.index[-1].date().isoformat(),
            "last_file_count": int(sessions.iloc[-1]), "covered": len(covered), "stocks": stocks, "matches": matches,
            "chosen_session": session is not None}


def saved_us_growth():
    if os.getenv("INVESTO_US_DISPLAY_RIGHTS", "").strip():
        report, _ = read_saved_screen(LICENSED_KEY)
        if report:
            return report
    return read_saved_screen(RESEARCH_KEY)[0] if local_preview_enabled() else None


def show_us_price_returns(report, symbol):
    stock = (report or {}).get("stocks", {}).get(ticker_key(symbol))
    if not stock:
        st.caption("Adjusted share-price history is unavailable for this listing in the saved US dataset.")
        return
    rows = []
    for period, (label, _) in PERIODS.items():
        change = stock["returns"].get(period)
        rows.append({"Period": label, "Return": f"{change:+.2f}%" if change is not None else "N/A",
                     "Comparison close": stock["anchors"].get(period, "N/A")})
    st.table(rows)
    show_growth_source(report)


def show_growth_source(report):
    st.caption(f"US session {report['session']} · {report['basis_label']} · {report['source']}")
    if report["scope"] == "research":
        st.caption(f"Local research coverage · {report['universe']}")
    if report["last_file_session"] > report["session"]:
        st.caption(f"The newer file covers {report['last_file_count']:,} listings on {report['last_file_session']}. "
                   + ("The screen uses the session selected during import." if report.get("chosen_session")
                      else "The screen uses the latest session with broad coverage."))


def show_recovery_table(rows, *, key):
    frame = pd.DataFrame([{"Company": row["name"], "Symbol": row["symbol"], "Exchange": row["exchange"],
                           "Sector": row["sector"] or "N/A", "Close ($)": row["price"],
                           **{f"{period.upper()} (%)": row["returns"][period] for period in RECOVERY}} for row in rows])
    config = {"Close ($)": st.column_config.NumberColumn(format="%.2f"),
              **{f"{period.upper()} (%)": st.column_config.NumberColumn(format="%+.2f") for period in RECOVERY}}
    return st.dataframe(frame, hide_index=True, width="stretch", height=min(450, 35 + 36 * len(rows)),
                        column_config=config, key=key, on_select="rerun", selection_mode="single-row").selection.rows


def us_recovery_rows(report):
    return [report["stocks"][ticker] for ticker in report["matches"]]


def show_us_recovery(report, details):
    st.caption("1Y < 0% · 6M < 0% · 1M > 0%")
    if not report:
        st.info("No approved US closing-price snapshot is available for this screen.")
        return
    if report["session"] < latest_complete_day().date().isoformat():
        st.warning(f"Stale US prices. Showing the verified {report['session']} close while awaiting a newer complete session.")
    rows = price_sector_rows(us_recovery_rows(report), "us_recovery", currency="$")
    st.caption(f"{len(rows):,} matches shown · {report['covered']:,} of {len(report['stocks']):,} listings screened")
    show_growth_source(report)
    if not rows:
        st.info("No US listings match these conditions and filters.")
        return
    order = sha256(",".join(row["symbol"] for row in rows).encode()).hexdigest()[:16]
    selected = show_recovery_table(rows, key=f"us_recovery:{report['session']}:{order}")
    if selected and selected[0] < len(rows):
        details(rows[selected[0]])


def build_us_report(prices, profiles, *, basis, source, universe, licensed, session=None):
    from us_stocks import us_directory

    directory = {ticker_key(row["symbol"]): row | {"sector": None} for row in us_directory()["data"] or []}
    if profiles:
        profile_rows = pd.read_csv(profiles, dtype=str).dropna(subset=["ticker", "sector"])
        for ticker, sector in profile_rows[["ticker", "sector"]].itertuples(index=False, name=None):
            if (key := ticker_key(ticker)) in directory:
                directory[key]["sector"] = sector
    prices = load_prices(prices, basis)
    report = calculate_growth(prices, directory, session)
    closing_session = pd.Timestamp(report["session"])
    chart_prices = prices.loc[
        prices["ticker"].isin(report["stocks"])
        & prices["date"].between(closing_session - pd.DateOffset(years=1), closing_session)
    ]
    report["history"] = {
        ticker: [[day.date().isoformat(), float(close)] for day, close in
                 bars[["date", "adj_close"]].itertuples(index=False, name=None)]
        for ticker, bars in chart_prices.groupby("ticker", sort=False)
    }
    report.update(source=source, universe=universe, scope="licensed" if licensed else "research",
                  basis_label="Split-adjusted price returns" if basis == "split" else "Split- and dividend-adjusted returns",
                  imported_at=datetime.now(timezone.utc).isoformat())
    return report


def save_us_report(report):
    key = LICENSED_KEY if report["scope"] == "licensed" else RESEARCH_KEY
    snapshot(key, report)
    read_saved_screen.clear(key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prices", type=Path, nargs="+")
    parser.add_argument("--profiles", type=Path)
    parser.add_argument("--session", type=pd.Timestamp)
    parser.add_argument("--basis", choices=("split", "total-return"), default="total-return")
    parser.add_argument("--source", required=True)
    parser.add_argument("--universe", required=True)
    parser.add_argument("--licensed", action="store_true")
    args = parser.parse_args()
    if args.licensed and not os.getenv("INVESTO_US_DISPLAY_RIGHTS", "").strip():
        parser.error("The hosted import requires a US market-data display permission reference.")
    report = build_us_report(args.prices, args.profiles, basis=args.basis, source=args.source,
                             universe=args.universe, licensed=args.licensed, session=args.session)
    if not report["covered"]:
        parser.error("No stock has all three comparison periods. Check the historical price files.")
    save_us_report(report)
    print(f"{report['session']}: {len(report['matches'])} recovery matches, {report['covered']} screened, "
          f"{len(report['stocks'])} listings with a closing price")


if __name__ == "__main__":
    main()
