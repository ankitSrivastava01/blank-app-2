"""Display the saved Top Stocks rankings."""

from datetime import datetime

import streamlit as st

import penny_data
import nse_daily
from daily_news import market_news
from india_dashboard import show_news_channels
from intraday import show_intraday
from investo_data import IST
from market_outlook import show_forecast, show_mergers
from market_research import research_report
from stock_signals import (MODES, MOMENTUM, expected_close_session, saved_screens,
                           show_signal_screen, verified_recovery_report)


@st.fragment(run_every=2)
def show_pending_refresh(job, market):
    if job.done():
        st.rerun()
    st.caption(f"Checking for updated {market} closing prices…")


def show_top_stocks(refresh_job=None):
    st.header("Top Stocks")
    st.caption("Screen NSE and BSE listings by price performance, company results and news.")
    views = ["Stock screens", "Intraday", "Market News", "Mergers & Acquisitions", "Top 12 AI Forecast"]
    if nse_daily.enabled():
        views.insert(0, "NSE daily prices")
    view = st.segmented_control("India market view", views, default=views[0], key="india_top_view")
    if view == "Market News":
        show_news_channels(market_news("IN"))
        return
    if view == "Mergers & Acquisitions":
        show_mergers("IN")
        return
    if refresh_job is not None and not refresh_job.done():
        show_pending_refresh(refresh_job, "NSE and BSE")
    if view == "NSE daily prices":
        nse_daily.show_prices()
        return
    try:
        config = penny_data.provider()
    except ValueError as exc:
        st.warning(str(exc))
        config = None
    config = config if config and config[0] == "licensed" else None
    if view == "Intraday":
        show_intraday(config)
        return
    if view == "Top 12 AI Forecast":
        show_india_forecast(config, saved_screens(config))
        return
    show_daily_screens(config)


@st.fragment(run_every=60)
def show_daily_screens(config):
    st.caption("Daily rankings use completed sessions. The app checks for a new weekday close from 5 PM IST.")
    show_signal_screen(saved_screens(config), licensed=bool(config))


def show_india_forecast(config, payload):
    expected = expected_close_session(datetime.now(IST))
    rows, session, source = [], None, ""
    if config:
        report = verified_recovery_report((payload or {}).get("screens", {}).get(MODES[1]))
        if report:
            session = report["expected_session"]
            rows = [row for row in report["records"] if MOMENTUM in row["groups"] and row["session"] == session]
            source = ", ".join(sorted({row["source"] for row in rows if row.get("source")})) or "Licensed NSE/BSE feed"
    else:
        report = research_report(expected)
        if report:
            session = report["session"]
            rows = [row | {"returns": {period: row[period] for period in ("1y", "6m", "1m", "1w", "1d")}}
                    for row in report["rows"]]
            source = report.get("source", "TejHQ local research")
    show_forecast("IN", rows, session, source, expected)
