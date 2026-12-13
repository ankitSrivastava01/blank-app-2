"""Official NSE cash-market final reports, stored by trading date."""

import logging
import os
from contextlib import contextmanager
from datetime import timedelta

import pandas as pd
import streamlit as st

import investo_data
import investo_store
import penny_data
from market_data import number
from penny_company import local_preview_enabled

LOG = logging.getLogger(__name__)


class PriceStoreError(RuntimeError):
    pass


@contextmanager
def price_db():
    """Keep market prices isolated from private accounts and news snapshots."""
    url = os.getenv("INVESTO_PRICES_DATABASE_URL", "").strip()
    try:
        if not url:
            with investo_store.database() as db:
                yield db.cursor(), "?"
            return
        import psycopg
        with psycopg.connect(url, connect_timeout=5, prepare_threshold=None) as db, db.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '15s'")
            cur.execute("SET LOCAL search_path = investo_prices")
            yield cur, "%s"
    except Exception as exc:
        LOG.error("NSE %s storage failed: %s sqlstate=%s", "PostgreSQL" if url else "SQLite",
                  type(exc).__name__, getattr(exc, "sqlstate", None))
        raise PriceStoreError("Could not access saved NSE prices.") from None


def read_rows(query, params=()):
    with price_db() as (cur, marker):
        cur.execute(query.replace("?", marker), params)
        return [tuple(row) for row in cur.fetchall()]


def enabled():
    return local_preview_enabled() or (
        os.getenv("INVESTO_PENNY_PROVIDER", "").strip().lower() == "exchange"
        and bool(os.getenv("INVESTO_PENNY_DISPLAY_RIGHTS", "").strip()))


def background_import_enabled():
    return enabled() and os.getenv("INVESTO_NSE_EXTERNAL_COLLECTOR", "").lower() != "true"


def save_report(content, day):
    rows = penny_data.parse_bhavcopy(content, "NSE", day, {})
    records = []
    for row in rows:
        volume = number(row["volume"])
        if not row["symbol"] or not row["price"] or row["price"] <= 0 or volume is None or volume < 0:
            continue
        if volume and (not all(row[k] and row[k] > 0 for k in ("open", "low", "high"))
                       or not row["low"] <= row["open"] <= row["high"]):
            continue
        records.append((day.isoformat(), row["isin"], row["series"], row["symbol"], row["name"],
                        row["open"], row["high"], row["low"], row["price"], row["previous_close"],
                        int(volume), number(row["traded_value"])))
    if len(records) < 500:
        raise ValueError("Incomplete NSE final report")
    with price_db() as (cur, marker):
        cur.execute(f"DELETE FROM nse_daily_prices WHERE session={marker}", (day.isoformat(),))
        cur.executemany(f"INSERT INTO nse_daily_prices VALUES ({','.join([marker] * 12)})", records)
    return len(records)


def latest_session():
    return read_rows("SELECT MAX(session) FROM nse_daily_prices")[0][0]


@st.cache_data(ttl=60, show_spinner=False)
def market_breadth(cutoff):
    rows = read_rows("""
        SELECT session, COUNT(*),
               SUM(CASE WHEN close > previous_close THEN 1 ELSE 0 END),
               SUM(CASE WHEN close < previous_close THEN 1 ELSE 0 END)
        FROM nse_daily_prices
        WHERE volume > 0 AND previous_close > 0 AND session <= ?
        GROUP BY session ORDER BY session DESC LIMIT 1
    """, (cutoff,))
    if rows:
        session, total, advances, declines = rows[0]
        return dict(session=session, total=total, advances=advances,
                    declines=declines, unchanged=total - advances - declines)


def backfill(expected, days):
    first = expected - timedelta(days=days - 1)
    saved = {row[0] for row in read_rows(
        "SELECT DISTINCT session FROM nse_daily_prices WHERE session BETWEEN ? AND ?",
        (first.isoformat(), expected.isoformat()))}
    for offset in range(days):
        day = first + timedelta(days=offset)
        if day.weekday() < 5 and day.isoformat() not in saved:
            download_session(day)


def download_session(day):
    try:
        url = penny_data.EXCHANGE_REPORTS["NSE"].format(day=day)
        content = investo_data.get(url).content
    except Exception as exc:
        response = getattr(exc, "response", None)
        LOG.warning("NSE Bhavcopy download failed session=%s error=%s http=%s code=%s",
                    day, type(exc).__name__, getattr(response, "status_code", None), getattr(exc, "code", None))
        return False
    try:
        count = save_report(content, day)
        LOG.info("Saved NSE Bhavcopy session=%s rows=%s", day, count)
        return True
    except PriceStoreError:
        raise
    except Exception as exc:
        LOG.warning("NSE Bhavcopy validation failed session=%s bytes=%s error=%s", day, len(content), type(exc).__name__)
        return False


def refresh(expected):
    try:
        previous = latest_session()
    except PriceStoreError:
        return
    for offset in range(8):
        day = expected - timedelta(days=offset)
        if previous and day.isoformat() <= previous:
            break
        if day.weekday() >= 5:
            continue
        try:
            if download_session(day):
                return
        except PriceStoreError:
            return


@st.fragment(run_every=60)
def show_prices():
    try:
        render_prices()
    except PriceStoreError:
        st.warning("Saved NSE prices could not be read. The app will retry automatically.")


RANKINGS = {
    "Top gainers": ("Change %", False),
    "Top losers": ("Change %", True),
    "Highest volume": ("Volume", False),
    "Highest turnover": ("Turnover", False),
}


def rank_prices(frame, ranking):
    if ranking == "All listings":
        return frame
    column, ascending = RANKINGS[ranking]
    eligible = frame["Volume"].gt(0) & (frame[column].lt(0) if ascending else frame[column].gt(0))
    return frame.loc[eligible].sort_values([column, "Symbol", "Series"], ascending=[ascending, True, True])


def render_prices():
    sessions = [row[0] for row in read_rows("SELECT DISTINCT session FROM nse_daily_prices ORDER BY session DESC")]
    if not sessions:
        st.info("Waiting for the first NSE final report. The app retries automatically.")
        return
    selection = st.selectbox("Closing session", ["Latest", *sessions])
    session = sessions[0] if selection == "Latest" else selection
    st.caption(f"NSE final Bhavcopy · {session} · Unadjusted prices in rupees · Published after market close")
    frame = pd.DataFrame(read_rows("""
        SELECT symbol, name, series, open, high, low, close,
               CASE WHEN previous_close > 0 THEN 100 * (close / previous_close - 1) END, volume, traded_value, isin
        FROM nse_daily_prices WHERE session=? ORDER BY traded_value DESC NULLS LAST
    """, (session,)), columns=["Symbol", "Company", "Series", "Open", "High", "Low", "Close",
                              "Change %", "Volume", "Turnover", "ISIN"])
    ranking = st.radio("Daily rankings", ["All listings", *RANKINGS], horizontal=True)
    frame["Change %"] = pd.to_numeric(frame["Change %"])
    frame = rank_prices(frame, ranking).copy()
    frame["Change %"] = frame["Change %"].round(2)
    search = st.text_input("Find an NSE symbol or company").strip()
    if search:
        frame = frame[frame.Symbol.str.contains(search, case=False, regex=False)
                      | frame.Company.str.contains(search, case=False, regex=False)]
    st.caption(f"{len(frame):,} listings · Select a row for saved closing prices")
    chosen = st.dataframe(frame, hide_index=True, width="stretch", on_select="rerun",
                          selection_mode="single-row", key=f"nse:{session}:{ranking}:{search}").selection.rows
    if chosen and chosen[0] < len(frame):
        row = frame.iloc[chosen[0]]
        history = pd.DataFrame(read_rows("""
            SELECT session, close FROM nse_daily_prices
            WHERE isin=? AND series=? AND session<=? ORDER BY session DESC LIMIT 252
        """, (row.ISIN, row.Series, session)), columns=["Date", "Close"])
        if len(history) > 1:
            st.line_chart(history.iloc[::-1], x="Date", y="Close")
        else:
            st.caption("The chart needs at least two saved sessions for this listing.")
    st.link_button("NSE reports", "https://www.nseindia.com/all-reports")
