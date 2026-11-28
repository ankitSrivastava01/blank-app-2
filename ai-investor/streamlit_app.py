"""Entry point for NSE stock search."""

import streamlit as st

from india_dashboard import stock_search, top_stock_cases

st.set_page_config(page_title="Stock search", page_icon="📈", layout="centered")


def dashboard():
    view = st.segmented_control("Dashboard", ["Stock search", "Top stocks"], default="Stock search",
                                label_visibility="collapsed")
    if view == "Stock search":
        stock_search()
    elif view == "Top stocks":
        st.title("Top stocks")
        top_stock_cases()


def india():
    dashboard()


st.navigation([st.Page(dashboard, title="Stock research", default=True),
               st.Page(india, title="Stock search", url_path="india")], position="hidden").run()
