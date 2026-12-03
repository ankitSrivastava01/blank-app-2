"""US equity search and market movers for the InvestoAI dashboard."""

import json
import re
from datetime import datetime
from html import escape

import streamlit as st
import streamlit.components.v1 as components

from company_growth import sec_get
from company_announcements import sec_filing_rows
from india_dashboard import company_press_headlines, show_headlines
from investo_data import IST, last_good


SEC_DIRECTORY = "https://www.sec.gov/files/company_tickers_exchange.json"
US_EXCHANGES = ("Nasdaq", "NYSE", "CBOE", "TXSE")
CHART_EXCHANGES = {"Nasdaq": "NASDAQ", "NYSE": "NYSE"}
TV_MARKET = "https://www.tradingview.com/markets/stocks-usa/"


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


@st.cache_data(ttl=900, show_spinner=False)
def recent_filings(cik):
    try:
        payload = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        if int(payload["cik"]) == cik:
            return sec_filing_rows(payload, cik, limit=8)
    except Exception:
        # The SEC may reject requests or be temporarily unavailable.
        return None
    return None


def tradingview_widget(kind, settings, height, link, label):
    config = json.dumps(settings).replace("<", "\\u003c")
    html = f"""
        <style>
            html, body {{ margin: 0; height: 100%; color: #adbdce; font: 13px system-ui, sans-serif; }}
            a {{ color: #8de6d1; }}
            .tradingview-widget-copyright {{ padding-top: 5px; }}
        </style>
        <div class="tradingview-widget-container" style="height:100%;width:100%">
            <div class="tradingview-widget-container__widget" style="height:calc(100% - 28px);width:100%"></div>
            <div class="tradingview-widget-copyright">
                <a href="{escape(link, quote=True)}" target="_blank" rel="noopener nofollow">
                    <span class="blue-text">{escape(label)}</span>
                </a><span class="trademark"> by TradingView</span>
            </div>
            <script src="https://s3.tradingview.com/external-embedding/embed-widget-{kind}.js" async>
                {config}
            </script>
        </div>
    """
    if hasattr(st, "iframe"):
        st.iframe(html, height=height)
    else:
        components.html(html, height=height, scrolling=False)


def show_stock_chart(row):
    exchange = CHART_EXCHANGES.get(row["exchange"])
    if not exchange:
        st.info("An embedded price chart is unavailable for this exchange.")
        return
    symbol = row["symbol"].replace("-", ".")
    tradingview_widget(
        "advanced-chart",
        {"symbol": f"{exchange}:{symbol}", "interval": "D", "timezone": "America/New_York", "locale": "en",
         "theme": "dark", "autosize": True, "style": "1", "hide_side_toolbar": True,
         "allow_symbol_change": False, "withdateranges": True},
        485, f"https://www.tradingview.com/symbols/{exchange}-{symbol}/", f"{row['symbol']} chart",
    )
    st.caption("Prices shown in USD. TradingView coverage and delays vary by exchange.")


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
    st.subheader(row["name"])
    st.caption(f"{row['exchange']} · {row['symbol']}")
    panel = st.segmented_control("Company research", ["Chart", "News", "SEC filings"], default="Chart",
                                 key=f"us_company:{row['cik']}:{row['symbol']}") or "Chart"
    if panel == "Chart":
        show_stock_chart(row)
    elif panel == "News":
        headlines = company_press_headlines({"Company": row["name"], "Symbol": row["symbol"],
                                            "Exchange": row["exchange"], "Region": "US"})
        show_headlines(headlines, "No matching company headlines from the past seven days.")
    else:
        filings = recent_filings(row["cik"])
        if filings is None:
            st.info("Recent SEC filings are temporarily unavailable.")
        elif not filings:
            st.caption("No recent filings were returned.")
        else:
            for item in filings:
                st.text(item["Headline"])
                st.caption(f"{item['Published']} · {item['Source']}")
                st.link_button("Read filing", item["Source URL"])
        st.link_button("View company on SEC EDGAR", f"https://www.sec.gov/edgar/browse/?CIK={row['cik']}")


def show_us_top_stocks():
    st.header("US Top Stocks")
    st.caption("Top gainers, top losers and most active stocks in TradingView’s US market feed.")
    tradingview_widget(
        "hotlists", {"exchange": "US", "colorTheme": "dark", "isTransparent": False, "locale": "en",
                     "width": "100%", "height": "100%", "showChart": False, "showSymbolLogo": True},
        420, TV_MARKET, "US market movers",
    )
    st.caption("Market rankings and update times come from TradingView. Quotes may be delayed.")
    st.link_button("Open US market rankings", TV_MARKET)
