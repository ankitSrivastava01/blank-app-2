"""Entry point for InvestoAI's India and US research dashboard."""

import sys
from pathlib import Path

import streamlit as st

# The Render service starts from this folder. Add the shared repository modules.
repository_root = str(Path(__file__).resolve().parents[1])
if repository_root not in sys.path:
    sys.path.append(repository_root)

from india_dashboard import stock_search
from top_stocks import show_top_stocks
from us_stocks import show_us_stock_search, show_us_top_stocks

st.set_page_config(page_title="InvestoAI | India and US equities", page_icon="📈", layout="wide")


def keep_section_selected():
    if st.session_state.market_section is None:
        st.session_state.market_section = st.session_state.get("last_market_section", "Stock search")
    else:
        st.session_state.last_market_section = st.session_state.market_section


def dashboard():
    st.html(Path(__file__).with_name("market_dashboard.css"))
    st.html("""
        <div class="investo-masthead">
            <div class="investo-mark" aria-hidden="true"><i></i><i></i><i></i></div>
            <div>
                <h1>InvestoAI</h1>
                <p>India and US equity research</p>
            </div>
            <span class="investo-exchanges">INDIA &amp; US</span>
        </div>
    """)
    with st.container(key="market_nav"):
        view = st.segmented_control("Dashboard", ["Stock search", "Top Stocks", "US Stock Search", "US Top Stocks"],
                                    default="Stock search", label_visibility="collapsed", key="market_section",
                                    on_change=keep_section_selected)
    if view == "Stock search":
        stock_search()
    elif view == "Top Stocks":
        show_top_stocks()
    elif view == "US Stock Search":
        show_us_stock_search()
    elif view == "US Top Stocks":
        show_us_top_stocks()


def india():
    dashboard()


st.navigation([st.Page(dashboard, title="Stock research", default=True),
               st.Page(india, title="Stock search", url_path="india")], position="hidden").run()
