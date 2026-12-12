"""US equity search and market movers for the InvestoAI dashboard."""

import re
from datetime import datetime

import pandas as pd
import streamlit as st

from company_growth import sec_get, sec_growth_rows
from daily_news import channel_rows, company_filings, company_media, market_news, show_refresh_time, track_company
from india_dashboard import render_guidance, show_headlines, show_news_channels
from investo_data import IST, last_good
from market_outlook import show_forecast, show_mergers
from price_chart import render_price_chart
from stock_intelligence import headline_payload
from top_stocks import show_pending_refresh
from us_market_growth import (latest_complete_day, saved_us_growth, show_growth_source, show_recovery_table, show_us_price_returns,
                              show_us_recovery, ticker_key, us_recovery_rows)


SEC_DIRECTORY = "https://www.sec.gov/files/company_tickers_exchange.json"
US_EXCHANGES = ("Nasdaq", "NYSE", "CBOE", "TXSE")


def load_directory():
    payload = sec_get(SEC_DIRECTORY)
    if payload.get("fields") != ["cik", "name", "ticker", "exchange"]:
        raise ValueError("Missing SEC exchange directory fields")
    listings = {}
    for cik, name, symbol, exchange in payload["data"]:
        if (exchange in US_EXCHANGES and isinstance(cik, int) and cik > 0 and isinstance(name, str)
                and name.strip() and isinstance(symbol, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", symbol)):
            listings.setdefault((exchange, symbol), dict(cik=cik, name=name.strip(), symbol=symbol, exchange=exchange))
    if len(listings) < 1000:
        raise ValueError("Incomplete SEC exchange directory")
    return sorted(listings.values(), key=lambda row: (row["symbol"], row["exchange"]))


@st.cache_data(ttl=900, show_spinner=False)
def us_directory():
    return last_good("us:sec-directory", [("SEC EDGAR", load_directory)], 30, reuse_research=True)


@st.cache_data(ttl=3600, max_entries=200, show_spinner=False)
def annual_financials(cik):
    try:
        payload = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
        if int(payload["cik"]) == cik:
            return sec_growth_rows(payload, cik)
    except Exception:
        return None
    return None


def show_sec_filings(cik):
    feed = company_filings(cik)
    show_refresh_time(feed)
    filings = feed.get("items")
    if filings is None:
        st.info("Recent SEC filings are temporarily unavailable.")
    elif not filings:
        st.caption("No recent filings were returned.")
    else:
        for item in filings:
            st.text(item["Headline"])
            st.caption(f"{item['Published']} · {item['Source']}")
            st.link_button("Read filing", item["Source URL"])
    st.link_button("View company on SEC EDGAR", f"https://www.sec.gov/edgar/browse/?CIK={cik}")


@st.fragment(run_every=1)
def show_ai_guidance(key, evidence, label):
    render_guidance(key, evidence, label)


def company_brief_evidence(row, financials, filings, news, price_report=None):
    trends = []
    for record in financials:
        change = record["YoY growth"]
        if change.endswith("%"):
            growth = float(change.removesuffix("%"))
            direction = "increased" if growth > 0 else "decreased" if growth < 0 else "was roughly unchanged"
            trends.append(f"{record['Metric']} {direction} from the prior fiscal year.")
        else:
            trends.append(f"{record['Metric']} has no meaningful year-over-year growth rate.")
    price_row = (price_report or {}).get("stocks", {}).get(ticker_key(row["symbol"]), {})
    price_trends = {}
    for key, label in (("1y", "one year"), ("6m", "six months"), ("1m", "one month")):
        change = price_row.get("returns", {}).get(key)
        if change is not None:
            price_trends[label] = "up" if change > 0 else "down" if change < 0 else "flat"
    return {
        "market": "US", "company": row["name"], "symbol": row["symbol"], "exchange": row["exchange"],
        "sec_annual_financial_trends": trends,
        "recent_sec_filing_types": [filing["Headline"].partition(": ")[2] for filing in filings],
        "media_headlines": headline_payload(news),
        "saved_share_price_trends": price_trends,
        "saved_price_session": price_report["session"] if price_trends else None,
    }


def show_company_growth(row, financials, price_report):
    st.markdown("#### Annual business growth")
    if financials:
        st.dataframe([{key: record[key] for key in ("Metric", "Current", "Previous", "YoY growth", "Period")}
                      for record in financials], hide_index=True, width="stretch")
        st.link_button("SEC annual financial facts", financials[0]["Source URL"])
    else:
        st.caption("Comparable annual revenue and earnings are unavailable.")
    st.markdown("#### Share-price returns")
    show_us_price_returns(price_report, row["symbol"])


def show_company_brief(row):
    st.markdown("#### AI company briefing")
    with st.spinner("Loading SEC financials, filings and company news…"):
        financials = annual_financials(row["cik"]) or []
        filings = (company_filings(row["cik"]).get("items") or [])[:4]
        media = company_media(row | {"region": "US"})
        news = (channel_rows(media) or [])[:5]
    price_report = saved_us_growth()
    evidence = company_brief_evidence(row, financials, filings, news, price_report)
    if financials or filings or news or evidence["saved_share_price_trends"]:
        st.caption("Ollama explains the reported financials, share-price trends and headlines available below.")
        show_ai_guidance(f"us_company_brief:{row['cik']}:{row['symbol']}", evidence, "Generate company briefing")
    else:
        st.info("No source evidence is available for this briefing.")
    show_company_growth(row, financials, price_report)
    with st.expander("Sources used for this briefing"):
        for filing in filings:
            st.caption(f"{filing['Headline']} · {filing['Published']} · SEC EDGAR")
            st.link_button("Read filing", filing["Source URL"])
        show_headlines(news, "No recent company headlines are available.")


def show_market_brief():
    st.caption("Summarize recent US market news. Market-mover prices and rankings are displayed in the separate market view.")
    with st.spinner("Loading saved US market news…"):
        feeds = market_news("US")
    media = (channel_rows(feeds["Media headlines"]) or [])[:3]
    official = [row for label, feed in feeds.items() if label != "Media headlines" for row in (channel_rows(feed) or [])[:1]]
    if media or official:
        evidence = {"market": "US", "scope": "Recent US equity market coverage", "media_headlines": headline_payload(media),
                    "official_updates": headline_payload(official)}
        show_ai_guidance("us_market_brief", evidence, "Summarize market news")
    report = saved_us_growth()
    if report and report["matches"]:
        st.markdown("#### Recovery growth table")
        st.caption("Top 10 matches by one-month return. Open Latest recovery for the full list.")
        rows = us_recovery_rows(report)[:10]
        selected = show_recovery_table(rows, key=f"us_brief_growth:{report['session']}")
        show_growth_source(report)
        if selected:
            show_company_brief(rows[selected[0]])
    show_news_channels(feeds)


def show_stock_chart(row):
    report = saved_us_growth()
    ticker = ticker_key(row["symbol"])
    history = (report or {}).get("history", {}).get(ticker)
    stock = (report or {}).get("stocks", {}).get(ticker)
    if not history or not stock or stock["exchange"] != row["exchange"]:
        st.info("Adjusted daily prices are unavailable for this listing in the saved US feed.")
        return
    prices = pd.DataFrame(history, columns=["Date", "Close"])
    prices["Date"] = pd.to_datetime(prices["Date"])
    render_price_chart(prices.set_index("Date"), "USD", f"us_{ticker}")
    show_market_data_source(report)


def show_market_data_source(report):
    if report["session"] < latest_complete_day().date().isoformat():
        st.warning(f"Stale US prices. Latest verified close {report['session']}.")
    show_growth_source(report)


def show_market_movers(report):
    if not report:
        st.info("No verified US closing-price snapshot is available for these rankings.")
        return
    tab = st.selectbox("Rank by", ["Top gainers", "Top losers", "Highest volume"], key="us_mover_rank")
    rows = list(report["stocks"].values())
    if tab == "Highest volume":
        eligible = [row for row in rows if row.get("volume", 0) > 0]
        ranked = sorted(eligible, key=lambda row: (-row["volume"], row["symbol"]))
    else:
        sign = 1 if tab == "Top gainers" else -1
        eligible = [row for row in rows if "1d" in row["returns"] and sign * row["returns"]["1d"] > 0]
        ranked = sorted(eligible, key=lambda row: (-sign * row["returns"]["1d"], row["symbol"]))
    st.caption(f"{len(ranked):,} matches across {len(rows):,} listings in the saved feed. Gainers and losers use adjusted daily returns.")
    show_market_data_source(report)
    if not ranked:
        st.info("No listings have matching data for this ranking.")
        return
    records = [{"Company": row["name"], "Symbol": row["symbol"], "Exchange": row["exchange"],
                "Close ($)": row["price"], "Daily change (%)": row["returns"].get("1d"), "Volume": row.get("volume")}
               for row in ranked[:25]]
    columns = {"Close ($)": st.column_config.NumberColumn(format="%.2f"),
               "Daily change (%)": st.column_config.NumberColumn(format="%+.2f"),
               "Volume": st.column_config.NumberColumn(format="localized")}
    selection = st.dataframe(records, width="stretch", hide_index=True, column_config=columns,
                             selection_mode="single-row", on_select="rerun", key=f"us_movers:{report['session']}:{tab}")
    if selection.selection.rows:
        show_company_brief(ranked[selection.selection.rows[0]])


def show_us_stock_search():
    st.header("US Stock Search")
    st.caption("Find US-listed companies by ticker or company name.")
    with st.spinner("Loading the SEC listing directory…"):
        feed = us_directory()
    if not feed["data"]:
        st.info("The SEC company directory is temporarily unavailable.")
        return
    with st.container(border=True):
        exchange = st.selectbox("Exchange", ["All US exchanges", *US_EXCHANGES])
        listings = {(row["exchange"], row["symbol"]): row for row in feed["data"]
                    if exchange == "All US exchanges" or row["exchange"] == exchange}
        if not listings:
            st.info("No listings are available for this exchange.")
            return
        selected = st.selectbox("Company or ticker", list(listings), index=None, placeholder="Search for Apple or AAPL",
                                format_func=lambda key: f"{key[1]} · {listings[key]['name']} · {key[0]}")
    fetched = datetime.fromisoformat(feed["fetched"]).astimezone(IST) if feed["fetched"] else None
    session = f" · Directory fetched {fetched:%d %b %Y}" if fetched else ""
    fallback = " · Saved directory" if feed["stale"] else ""
    st.caption(f"{len(listings):,} listings · SEC EDGAR{session}{fallback}")
    if selected is None:
        return
    row = listings[selected]
    company = row | {"region": "US"}
    track_company(company)
    st.subheader(row["name"])
    st.caption(f"{row['exchange']} · {row['symbol']}")
    panel = st.segmented_control("Company research", ["Growth analysis", "Chart", "News", "SEC filings", "AI Research"],
                                 default="Growth analysis", key=f"us_company:{row['cik']}:{row['symbol']}") or "Growth analysis"
    if panel == "Growth analysis":
        show_company_growth(row, annual_financials(row["cik"]) or [], saved_us_growth())
    elif panel == "Chart":
        show_stock_chart(row)
    elif panel == "News":
        show_news_channels({"Media headlines": company_media(company)})
        with st.expander("SEC filings"):
            show_sec_filings(row["cik"])
    elif panel == "SEC filings":
        show_sec_filings(row["cik"])
    else:
        show_company_brief(row)


def show_us_forecast(report):
    show_forecast("US", us_recovery_rows(report) if report else [], report and report["session"],
                  f"{report['source']} · {report['universe']}" if report else "",
                  latest_complete_day().date().isoformat())


def show_us_top_stocks(refresh_job=None):
    st.header("US Top Stocks")
    report = saved_us_growth()
    default = "Latest recovery" if report else "Market movers"
    panel = st.segmented_control("US market view", ["Latest recovery", "Market movers", "AI Market Briefing",
                                                    "Mergers & Acquisitions", "Top 12 AI Forecast"],
                                 default=default, key="us_top_view") or default
    if refresh_job is not None and not refresh_job.done() and panel in ("Latest recovery", "Top 12 AI Forecast"):
        show_pending_refresh(refresh_job, "US")
    if panel == "Mergers & Acquisitions":
        show_mergers("US")
        return
    if panel == "Top 12 AI Forecast":
        show_us_forecast(report)
        return
    if panel == "Latest recovery":
        show_us_recovery(report, show_company_brief)
        return
    if panel == "AI Market Briefing":
        show_market_brief()
        return
    show_market_movers(report)
