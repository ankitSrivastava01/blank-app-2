"""Timestamped Indian quotes, kept separate from completed-session rankings."""

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import quote as encode

import streamlit as st

import penny_data
from investo_data import IST
from market_data import number, yahoo_session
from penny_company import local_preview_enabled


@st.cache_data(ttl=55, max_entries=4, show_spinner=False)
def licensed_quotes(config, exchange):
    quotes = {}
    for raw in penny_data.licensed_listings(config[1], exchange):
        row = penny_data.normalize_listing(raw, exchange)
        if not row or row["demo"] or row["provider_stale"] or not row["price"] or len(row["as_of"]) <= 10:
            continue
        stamp = datetime.fromisoformat(row["as_of"])
        if row["session"] != stamp.date().isoformat():
            continue
        status = row["market_status"] or "Market status unknown"
        if row["delayed"]:
            status += " · Delayed"
        quotes[row["id"]] = row["price"], stamp, status
    return quotes


@st.cache_data(ttl=55, max_entries=128, show_spinner=False)
def research_quote(ticker):
    response = yahoo_session().get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encode(ticker, safe='')}",
        params={"range": "1d", "interval": "1m"}, timeout=8)
    response.raise_for_status()
    chart = response.json()["chart"]["result"][0]
    if chart["meta"]["symbol"] != ticker or chart["meta"]["currency"] != "INR":
        return None
    stamps = chart["timestamp"]
    closes = chart["indicators"]["quote"][0]["close"]
    if len(stamps) != len(closes):
        return None
    for stamp, value in zip(reversed(stamps), reversed(closes)):
        price = number(value)
        if price and price > 0:
            return price, datetime.fromtimestamp(stamp, IST), "One-minute bar · May be delayed"


@st.fragment(run_every=60)
def show_intraday(config):
    if not config and not local_preview_enabled():
        st.info("Intraday quotes require a licensed NSE/BSE feed on this server.")
        return
    exchange = st.radio("Exchange", ["NSE", "BSE"], horizontal=True)
    code = exchange == "BSE" and config is not None
    label = "BSE security code" if code else f"{exchange} symbol"
    symbol = st.text_input(label, "500325" if code else "RELIANCE", key=f"quote_{exchange}").strip().upper()
    if not re.fullmatch(r"[0-9]{6}" if code else r"[A-Z0-9&_-]{1,35}", symbol):
        st.info(f"Enter a valid {label}.")
        return
    source = config[2] if config else "Yahoo Finance"
    try:
        if config:
            quote = licensed_quotes(config, exchange).get(symbol)
        else:
            quote = research_quote(symbol + (".NS" if exchange == "NSE" else ".BO"))
    except Exception as exc:
        logging.getLogger(__name__).warning("Quote refresh failed (%s)", type(exc).__name__)
        quote = None
    now = datetime.now(IST)
    st.caption(f"{source} · Checked {now:%H:%M:%S} IST · Refreshes every minute while open")
    if not quote or quote[1] > now:
        st.info(f"No timestamped quote available for {exchange} {symbol}.")
        return
    price, stamp, status = quote
    if now - stamp > timedelta(minutes=2):
        st.warning("Last known price. The market may be closed or the quote delayed.")
    st.metric(f"{exchange} · {symbol}", f"₹{price:,.2f}")
    st.caption(f"Price as of {stamp:%d %b %Y, %H:%M:%S} IST · {status}")
