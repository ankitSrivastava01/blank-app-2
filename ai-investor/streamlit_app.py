"""Entry point for InvestoAI's India and US research dashboard."""

import os
import sys
from base64 import b64encode
from pathlib import Path

import streamlit as st

# The Render service starts from this folder. Add the shared repository modules.
repository_root = str(Path(__file__).resolve().parents[1])
if repository_root not in sys.path:
    sys.path.append(repository_root)

if os.environ.get("RENDER") == "true":
    sys.path.insert(0, str(Path(repository_root) / "stock-scout"))
    from scout_embed import show

    show()
    st.stop()

from daily_news import start_daily_news
from india_dashboard import stock_search
from market_outlook import show_market_news_outlook
from top_refresh import request_top_refresh, request_us_top_refresh, start_close_monitor
from top_stocks import show_top_stocks
from us_stocks import show_us_stock_search, show_us_top_stocks

APP_LOGO = Path(__file__).with_name("assets") / "investoai-logo.png"
LOGO_DATA = b64encode(APP_LOGO.read_bytes()).decode("ascii")
st.set_page_config(page_title="InvestoAI | India and US equities", page_icon=str(APP_LOGO), layout="wide")


def keep_section_selected():
    if st.session_state.market_section is None:
        st.session_state.market_section = st.session_state.get("last_market_section", "Market Outlook")
    else:
        st.session_state.last_market_section = st.session_state.market_section


def dashboard(default_section="Market Outlook"):
    start_daily_news()
    top_refresh = request_top_refresh()
    us_top_refresh = request_us_top_refresh()
    start_close_monitor()
    st.html(Path(__file__).with_name("market_dashboard.css"))
    st.html(f"""
        <div class="investo-masthead">
            <img class="investo-mark" src="data:image/png;base64,{LOGO_DATA}" alt="" width="52" height="52">
            <div>
                <h1>InvestoAI</h1>
                <p>India and US equity research</p>
            </div>
        </div>
    """)
    with st.container(key="market_nav"):
        view = st.segmented_control("Dashboard", ["Market Outlook", "Stock search", "Top Stocks",
                                                   "US Stock Search", "US Top Stocks"],
                                    default=default_section, label_visibility="collapsed", key="market_section",
                                    on_change=keep_section_selected)
    if view == "Market Outlook":
        with st.container(key="market_outlook_header"):
            heading, controls = st.columns([3, 1], vertical_alignment="center")
            with heading:
                st.header("Market Outlook")
            with controls:
                region = st.segmented_control("Market", ["India", "US"], default="India",
                                              label_visibility="collapsed") or "India"
        show_market_news_outlook("IN" if region == "India" else "US")
    elif view == "Stock search":
        stock_search()
    elif view == "Top Stocks":
        show_top_stocks(top_refresh)
    elif view == "US Stock Search":
        show_us_stock_search()
    elif view == "US Top Stocks":
        show_us_top_stocks(us_top_refresh)


def india():
    dashboard("Stock search")


st.navigation([st.Page(dashboard, title="Stock research", default=True),
               st.Page(india, title="Stock search", url_path="india")], position="hidden").run()
