"""Display the saved Top Stocks rankings."""

import streamlit as st

import penny_data
from stock_signals import saved_screens, show_signal_screen


def show_top_stocks():
    st.header("Top Stocks")
    st.caption("Screen NSE and BSE listings by price performance, company results and news.")
    try:
        config = penny_data.provider()
    except ValueError as exc:
        st.warning(str(exc))
        config = None
    config = config if config and config[0] == "licensed" else None
    show_signal_screen(saved_screens(config))
