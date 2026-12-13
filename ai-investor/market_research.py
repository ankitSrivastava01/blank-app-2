"""Import a personal-research screen from TejHQ's adjusted EOD Parquet files."""

import argparse
import sys
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.append(str(Path(__file__).resolve().parents[1]))

import investo_store
import yahoo_prices
from penny_company import local_preview_enabled
from stock_signals import RECOVERY_DIRECTIONS, price_sector_rows, read_saved_screen, show_recent_company_news


SNAPSHOT_KEY = "local-market-recovery:v1"
SOURCE_URL = "https://huggingface.co/datasets/tejhq/indian-markets"
SERIES = {"NSE": ("EQ", "BE", "BZ"), "BSE": ("A", "B", "T")}


def calculate_exchange(folder, exchange, session):
    start = session - pd.DateOffset(years=1, days=7)
    prices = pd.concat([
        pd.read_parquet(folder / f"{exchange.lower()}_{year}.parquet",
                        columns=["date", "symbol", "name", "isin", "series", "close", "adj_close", "volume"])
        for year in range(start.year, session.year + 1)
    ], ignore_index=True)
    prices["date"] = pd.to_datetime(prices["date"])
    previous_dates = prices.loc[prices["date"] < session, "date"]
    previous = previous_dates.max()
    prices = prices.loc[
        prices["date"].between(start, session)
        & prices["series"].isin(SERIES[exchange])
        & prices["isin"].str.fullmatch(r"INE[A-Z0-9]{8}[0-9]", na=False)
        & prices["adj_close"].gt(0)
        & prices["volume"].gt(0)
    ].sort_values(["date", "volume", "symbol"]).drop_duplicates(["date", "isin"], keep="last")
    current = prices[prices["date"].eq(session)].set_index("isin")
    if current.empty or pd.isna(previous):
        raise ValueError(f"No {exchange} prices for the requested session or its previous trading date.")
    comparisons = {"1y": session - pd.DateOffset(years=1), "6m": session - pd.DateOffset(months=6),
                   "1m": session - pd.DateOffset(months=1), "1w": session - pd.DateOffset(weeks=1), "1d": previous}
    returns = {}
    for period, target in comparisons.items():
        oldest = target if period == "1d" else target - pd.Timedelta(days=7)
        anchors = prices.loc[prices["date"].between(oldest, target)].drop_duplicates("isin", keep="last")
        returns[period] = 100 * (current["adj_close"] / anchors.set_index("isin")["adj_close"] - 1)
    returns = pd.DataFrame(returns).reindex(current.index)
    complete = returns.notna().all(axis=1)
    matches = returns.mul(pd.Series(RECOVERY_DIRECTIONS)).gt(0).all(axis=1)
    results = current.loc[matches, ["name", "symbol", "series", "close", "volume"]].join(returns[matches])
    results = results.reset_index().assign(exchange=exchange, session=session.date().isoformat())
    return results, {"traded": len(current), "covered": int(complete.sum()), "matches": len(results)}


def research_report(expected_session):
    if yahoo_prices.enabled():
        report, _ = read_saved_screen(yahoo_prices.SNAPSHOT)
        if report and report["session"] <= expected_session:
            return report
    if local_preview_enabled():
        report, _ = read_saved_screen(SNAPSHOT_KEY)
        if report and report["session"] <= expected_session:
            return report


def show_market_research(expected_session):
    report = research_report(expected_session)
    if not report or report["session"] > expected_session:
        return False
    session = report["session"]
    if report.get("source") == "Yahoo Finance":
        st.caption("Yahoo Finance · Delayed daily closes · NIFTY 50 companies and matched BSE listings")
    if report.get("source") == "Yahoo Finance" and session == yahoo_prices.previous_weekday(expected_session):
        st.caption(f"Closing session {session} · One weekday behind the expected close")
    elif session < expected_session:
        st.warning(f"Awaiting verified closing data for {expected_session}. Showing saved results from {session} (stale).")
    else:
        st.caption(f"Closing session {session}")
    if not report["rows"]:
        st.info("No listings with complete history met all five conditions.")
        show_price_sources(report)
        return True
    rows = price_sector_rows([row | {"price": row["close"]} for row in report["rows"]], "local_recovery")
    if not rows:
        st.info("No listings match the selected sector and price range.")
        show_price_sources(report)
        return True
    with st.container(key="recovery_counts"):
        totals = st.columns(3)
        totals[0].metric("Matches", f"{len(rows):,}", border=True)
        totals[1].metric("NSE", f"{sum(row['exchange'] == 'NSE' for row in rows):,}", border=True)
        totals[2].metric("BSE", f"{sum(row['exchange'] == 'BSE' for row in rows):,}", border=True)
    results = pd.DataFrame(rows).rename(columns={
        "name": "Company", "symbol": "Symbol", "exchange": "Exchange", "close": "Close (₹)",
        "series": "Series", "volume": "Volume", "isin": "ISIN", "session": "Session", "sector": "Sector",
        **{period: f"{period.upper()} (%)" for period in RECOVERY_DIRECTIONS},
    })
    return_columns = [f"{period.upper()} (%)" for period in RECOVERY_DIRECTIONS]
    results["Sector"] = results["Sector"].fillna("N/A")
    columns = ["Company", "Exchange", "Close (₹)", *return_columns, "Symbol", "Sector", "Volume", "Series", "ISIN", "Session"]
    # The recovery screen guarantees a sign for each return column.
    negative = [f"{period.upper()} (%)" for period, direction in RECOVERY_DIRECTIONS.items() if direction < 0]
    positive = [column for column in return_columns if column not in negative]
    table = results[columns].style.set_properties(subset=negative, color="#ff9ca8").set_properties(
        subset=positive, color="#7de6bc")
    st.caption("Select a row to read recent company news.")
    selection_key = sha256(repr([(row["exchange"], row["isin"]) for row in rows]).encode()).hexdigest()[:16]
    selected = st.dataframe(table, hide_index=True, width="stretch", height=460,
                            key=f"market_research:{session}:{selection_key}",
                            on_select="rerun", selection_mode="single-row",
                            column_config={
                                "Company": st.column_config.TextColumn(width="medium", pinned=True),
                                "Exchange": st.column_config.TextColumn(width="small"),
                                "Close (₹)": st.column_config.NumberColumn(format="%.2f"),
                                **{column: st.column_config.NumberColumn(width="small", format="%+.2f")
                                   for column in return_columns},
                            }).selection.rows
    if selected and selected[0] < len(rows):
        row = rows[selected[0]]
        with st.container(border=True):
            st.subheader(row["name"])
            show_recent_company_news(row)
    show_price_sources(report)
    return True


def show_price_sources(report):
    with st.expander("Data coverage and methodology"):
        if report.get("source") == "Yahoo Finance":
            st.caption("Returns use Yahoo adjusted closes. The price column shows the unadjusted close.")
            for exchange, counts in report["coverage"].items():
                st.caption(f"{exchange} · {counts['covered']} of {counts['traded']} traded listings with all five returns · {counts['matches']} matches")
            return
        st.caption("TejHQ end-of-day data for personal research. Includes NSE EQ/BE/BZ and BSE A/B/T. Dual listings count once per exchange.")
        for exchange, counts in report["coverage"].items():
            st.caption(f"{exchange} · {counts['covered']:,} of {counts['traded']:,} traded listings screened")
        st.caption("The source adjusts for splits, bonuses and dividends. Its factors exclude mergers, demergers, rights issues and buybacks.")
        st.link_button("TejHQ dataset", SOURCE_URL)


def save_market_research(folder, session):
    coverage, results = {}, []
    for exchange in SERIES:
        rows, coverage[exchange] = calculate_exchange(folder, exchange, pd.Timestamp(session))
        if not coverage[exchange]["covered"]:
            raise ValueError(f"No complete recovery price history for {exchange} on {session}.")
        results.append(rows)
    matches = pd.concat(results, ignore_index=True).sort_values(
        ["1m", "1d", "exchange", "symbol"], ascending=[False, False, True, True])
    report = dict(session=session.isoformat(), coverage=coverage, updated=datetime.now(timezone.utc).isoformat(),
                  rows=matches.to_dict("records"))
    investo_store.snapshot(SNAPSHOT_KEY, report)
    read_saved_screen.clear(SNAPSHOT_KEY)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("session", type=date.fromisoformat)
    args = parser.parse_args()
    report = save_market_research(args.folder, args.session)
    for exchange, counts in report["coverage"].items():
        print(exchange, counts)
    rows = report["rows"]
    print(f"{len(rows)} exchange listings, {len({row['isin'] for row in rows})} distinct ISINs")


if __name__ == "__main__":
    main()
