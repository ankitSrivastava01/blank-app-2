"""Indian Penny Stocks screens shared by the local and hosted dashboards."""

import sqlite3
from datetime import datetime

import pandas as pd
import streamlit as st

import investo_store as store
import penny_company
import penny_data as data

SCREENER = "indian-penny-stocks"
SESSION_WATCHLIST = object()
PRESETS = {"Below ₹10": 10.0, "Below ₹20": 20.0, "Below ₹50": 50.0, "Custom": None}
SORT_FIELDS = {**data.QUOTE_FIELDS, **data.FUNDAMENTAL_FIELDS}
DEFAULTS = {
    "preset": "Below ₹20", "minimum": 0.0, "maximum": 20.0, "exchange": "All exchanges",
    "min_cap": 0.0, "max_cap": 0.0, "min_turnover": 0.0, "max_debt": 0.0,
    "profitable": False, "sort": "traded_value", "descending": True,
}
LOCATORS = {
    "NSE": "https://betanseapi.nseindia.com/static/market-data/price-bands-surveillance-actions",
    "BSE": "https://www.bseindia.com/markets/MarketInfo/DispNewNoticesCirculars.aspx",
}
RISK_WARNING = "Low-priced stocks can involve high volatility, low liquidity and loss of capital."


def show_penny_stocks(*, guest_watchlist=False):
    st.header("Indian Penny Stocks")
    if guest_watchlist:
        st.caption(RISK_WARNING)
    else:
        st.warning(RISK_WARNING)
    try:
        config = data.provider()
    except ValueError as exc:
        st.error(str(exc))
        config = None
    try:
        if guest_watchlist:
            research_companies(config)
        else:
            view = st.radio("Penny stock view", ["Screener", "Company details", "Compare", "Watchlist"],
                            horizontal=True, key="penny_view")
            owner = st.session_state.get("workspace_owner") if st.session_state.get("account_email") else None
            render_view(view, owner, config)
    except (OSError, sqlite3.Error):
        st.error("Company data storage is temporarily unavailable. Try again shortly.")


def render_view(view, owner, config):
    if view == "Watchlist":
        watchlist(owner, config)
        return
    settings = load_preferences(owner)
    if view == "Screener":
        st.caption("Price thresholds are screening choices. There is no official penny stock definition implied here.")
        settings = filter_form(settings, owner)
    exchanges = data.EXCHANGES if settings["exchange"] == "All exchanges" or view != "Screener" else (
        settings["exchange"],)
    with st.spinner("Loading NSE and BSE listings…"):
        rows = available_quotes(config, exchanges, owner)
    if rows is None:
        if not config:
            st.info("No recent prices are available for the selected exchanges. The approved market feed is unconfigured.")
        return

    show_saved_coverage(rows)
    matches = data.screen(rows, settings)
    if view == "Screener":
        render_screener(matches)
    elif view == "Company details":
        company_details(config, rows, owner)
    else:
        comparison(config, rows)


def load_preferences(owner):
    if st.session_state.get("penny_preferences_owner", "") != owner:
        st.session_state.penny_preferences_owner = owner
        saved = store.screener_preferences(owner, SCREENER) if owner else {}
        st.session_state.penny_preferences = DEFAULTS | saved
        for field in DEFAULTS:
            st.session_state.pop(f"penny_{field}", None)
    return st.session_state.penny_preferences


def filter_form(settings, owner):
    with st.expander("Screener filters", expanded=True):
        preset = st.selectbox("Maximum share price", list(PRESETS), index=list(PRESETS).index(settings["preset"]),
                              key="penny_preset")
        with st.form("penny_filters"):
            maximum = PRESETS[preset]
            if maximum is None:
                maximum = st.number_input("Custom price ceiling (₹, exclusive)", 0.01, 1_000_000.0,
                                          float(settings["maximum"]), step=1.0, key="penny_maximum")
            minimum = st.number_input("Minimum price (₹, inclusive)", 0.0, 1_000_000.0, float(settings["minimum"]),
                                      step=1.0, key="penny_minimum")
            exchanges = ("All exchanges", *data.EXCHANGES)
            exchange = st.selectbox("Exchange", exchanges, index=exchanges.index(settings["exchange"]),
                                    key="penny_exchange")
            with st.expander("Market cap, liquidity and financial filters"):
                st.caption("Zero disables a numeric filter. Active filters require a reported value.")
                min_cap = st.number_input("Minimum market cap (₹ crore)", 0.0, value=float(settings["min_cap"]),
                                          step=1.0, key="penny_min_cap")
                max_cap = st.number_input("Maximum market cap (₹ crore)", 0.0, value=float(settings["max_cap"]),
                                          step=1.0, key="penny_max_cap")
                min_turnover = st.number_input("Minimum daily traded value (₹)", 0.0,
                                               value=float(settings["min_turnover"]), step=100_000.0,
                                               key="penny_min_turnover")
                max_debt = st.number_input("Maximum debt/equity (×)", 0.0, value=float(settings["max_debt"]),
                                           step=0.1, key="penny_max_debt")
                profitable = st.checkbox("Positive annual net profit only", value=settings["profitable"],
                                         key="penny_profitable")
            sort = st.selectbox("Sort by", list(SORT_FIELDS), format_func=SORT_FIELDS.get,
                                index=list(SORT_FIELDS).index(settings["sort"]), key="penny_sort")
            descending = st.checkbox("Highest first", value=settings["descending"], key="penny_descending")
            if not st.form_submit_button("Apply filters", type="primary"):
                return settings
    if minimum >= maximum or (max_cap and min_cap > max_cap):
        st.error("Enter a minimum price below the ceiling and a valid market-cap range.")
        return settings
    settings = dict(preset=preset, minimum=minimum, maximum=maximum, exchange=exchange, min_cap=min_cap,
                    max_cap=max_cap, min_turnover=min_turnover, max_debt=max_debt,
                    profitable=profitable, sort=sort, descending=descending)
    if owner:
        store.save_screener_preferences(owner, SCREENER, settings)
    st.session_state.penny_preferences = settings
    return settings


def load_listings(config, exchanges, *, notices=True):
    rows, available = [], []
    for exchange in exchanges:
        feed = data.listings(config, exchange)
        if feed["data"] is None:
            if notices:
                st.warning(f"{exchange} listings are temporarily unavailable.")
            continue
        available.append(exchange)
        for row in feed["data"]:
            rows.append({**row, "feed_source": feed["source"], "fetched": feed["fetched"],
                         "stale": feed["stale"] or row["provider_stale"] or data.stale(row["as_of"])})
    return rows if available else None


def available_quotes(config, exchanges, owner, *, notices=True):
    current = load_listings(config, exchanges, notices=notices) if config else None
    if owner is not SESSION_WATCHLIST or not penny_company.local_preview_enabled():
        return current
    rows = current or []
    covered = {row["exchange"] for row in rows}
    saved = [row for exchange in exchanges if exchange not in covered for row in penny_company.saved_quotes(exchange)]
    return [*rows, *saved] if saved else current


def show_saved_coverage(rows):
    saved = [row for row in rows if row.get("saved_preview")]
    if not saved:
        return
    for exchange in data.EXCHANGES:
        quotes = [row for row in saved if row["exchange"] == exchange]
        if quotes:
            day = max(row["as_of"] for row in quotes)
            st.caption(f"{exchange} saved prices · {len(quotes):,} listings · Latest session {display_time(day)}")
    st.caption("Saved prices are historical. Fields absent from the saved records appear as N/A.")


def formatted(value):
    if value is None:
        return "N/A"
    if isinstance(value, (int, float)):
        return f"{value:,.2f}".removesuffix(".00")
    return str(value)


def display_time(value):
    value = data.as_of(value)
    if not value:
        return "N/A"
    return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M IST" if "T" in value else "%d %b %Y")


def labels(row):
    flags = [label for label, active in (("Demo", row["demo"]), ("Stale", row["stale"]),
                                        ("Delayed", row["delayed"])) if active]
    return " · ".join(flags) or "Provider feed"


def listing_key(row):
    return f"{row['id']}.{'NS' if row['exchange'] == 'NSE' else 'BO'}"


def listing_label(row):
    return f"{row['name']} ({row['symbol']} · {row['exchange']})"


def watch_entries(owner):
    if owner is SESSION_WATCHLIST:
        return list(st.session_state.get("penny_session_watchlist", {}).values())
    return store.watchlist(owner)


def add_listing_to_watchlist(owner, row):
    key = listing_key(row)
    alias = f"{row['symbol']}.BO" if row["exchange"] == "BSE" else ""
    if owner is SESSION_WATCHLIST:
        items = st.session_state.setdefault("penny_session_watchlist", {})
        items[key] = {"symbol": key, "alias": alias, "name": row["name"]}
    else:
        store.add_watch(owner, key, alias, row["name"])


def quote_row(row):
    flags = data.risk_flags(row)
    checked = all(row[field] is not None for field in ("traded_value", "net_profit", "debt_to_equity", "pledged_pct"))
    return {"Company": row["name"], "Symbol": row["symbol"], "Exchange": row["exchange"],
            **{label: formatted(row[field]) for field, label in data.QUOTE_FIELDS.items()},
            "Last updated": display_time(row["as_of"]), "Fetched": display_time(row["fetched"]), "Feed": labels(row),
            "Source": row["feed_source"], "Risk flags": ", ".join(flags) if flags else "None triggered" if checked else "N/A"}


def render_screener(rows):
    with st.expander("How risk flags are calculated"):
        st.write("Low liquidity uses daily traded value below ₹1 lakh. Annual loss uses reported annual net profit "
                 "below zero. High debt uses debt/equity of 2× or more. A promoter pledge uses any reported "
                 "pledge above zero. Each rule requires its underlying data.")
    if not rows:
        st.info("No listings match these filters with the available data.")
        return
    st.caption(f"{len(rows):,} listings. Trading and financial fields use the units displayed in the table.")
    event = st.dataframe([quote_row(row) for row in rows], hide_index=True, width="stretch", height=420,
                         on_select="rerun", selection_mode="single-row", key="penny_results")
    selection = event.selection.rows
    if selection and selection[0] < len(rows):
        selected = rows[selection[0]]
        st.button(f"View {selected['symbol']} details", on_click=open_company, args=(listing_key(selected),))


def open_company(key):
    st.session_state.penny_requested_company = key
    st.session_state.penny_view = "Company details"


def company_details(config, rows, owner):
    options = {listing_key(row): row for row in sorted(rows, key=listing_label)}
    if not options:
        st.info("No companies are available.")
        return
    requested = st.session_state.pop("penny_requested_company", None)
    if requested in options:
        st.session_state.penny_company = requested
    elif st.session_state.get("penny_company") not in options:
        st.session_state.pop("penny_company", None)
    selected = st.selectbox("Company or symbol", list(options), index=None, placeholder="Search NSE and BSE companies",
                            format_func=lambda key: f"{options[key]['symbol']} · {options[key]['name']} · {options[key]['exchange']}",
                            key="penny_company")
    if selected is None:
        return
    render_company_details(config, options[selected], owner)


def research_companies(config):
    ceiling = DEFAULTS["maximum"]
    with st.spinner("Loading company listings…"):
        quotes = available_quotes(config, data.EXCHANGES, SESSION_WATCHLIST, notices=False) or []
    matches = [row for row in quotes if row["price"] is not None and 0 < row["price"] < ceiling]
    if not matches:
        st.info("No listings with a reported price below this cutoff are available.")
        return
    with st.container(border=True):
        st.caption(f"{len(matches):,} listings with a reported price below ₹{ceiling:g}")
        company_details(config, matches, SESSION_WATCHLIST)


def render_company_details(config, row, owner):
    selected = listing_key(row)
    st.subheader(listing_label(row))
    if owner is SESSION_WATCHLIST:
        with st.spinner("Loading share-price history…"):
            history = company_price_history(config, row)
        prices = (history or {}).get("data") or {}
        if row["price"] is None and prices.get("adjustment") == "close":
            row = row | {"price": prices["closes"][prices["as_of"]], "as_of": prices["as_of"],
                         "feed_source": history["source"], "fetched": history["fetched"],
                         "stale": history["stale"] or data.stale(prices["as_of"]), "delayed": True}
    price_column = st
    if owner is SESSION_WATCHLIST:
        price_column, cap_column = st.columns(2)
        cap_column.metric("Market cap", f"₹{row['market_cap']:,.2f}" if row["market_cap"] is not None else "N/A",
                          border=True)
    price_column.metric("Share price", f"₹{row['price']:,.2f}" if row["price"] is not None else "N/A",
                        f"{row['change_pct']:+.2f}%" if row["change_pct"] is not None else None, border=True)
    st.caption(f"{row['feed_source']} · {labels(row)} · As of {display_time(row['as_of'])} · "
               f"Fetched {display_time(row['fetched'])}")
    if owner is SESSION_WATCHLIST:
        share_price_chart(history)
        with st.expander("Company overview", expanded=True):
            penny_company.render(config, row, overview_only=True)
        return
    if owner:
        watched = {item["symbol"] for item in watch_entries(owner)}
        if st.button("Add to watchlist", disabled=selected in watched):
            add_listing_to_watchlist(owner, row)
            st.rerun()
        if selected in watched:
            st.caption("In your watchlist")
    else:
        st.caption("Log in to save this listing to your watchlist.")
    market_details(config, row)


def company_price_history(config, row):
    feed = data.adjusted_history(config, row["exchange"], row["id"]) if config else None
    if feed and feed["data"] and feed["data"]["closes"]:
        return feed
    if penny_company.local_preview_enabled():
        symbol = listing_key(row)
        alias = f"{row['symbol']}.BO" if row["exchange"] == "BSE" and row["symbol"] != row["id"] else ""
        history = data.data.history(symbol, alias)
        closes = {bar["Date"]: bar["Close"] for bar in history["data"] or []}
        if closes:
            return history | {"data": {"closes": closes, "as_of": max(closes), "adjustment": "close",
                                       "stale": history["stale"], "delayed": True, "demo": False}}
    if row["as_of"] and row["price"] is not None and row["price"] > 0:
        day = row["as_of"][:10]
        return data.data.result({"closes": {day: row["price"]}, "as_of": day, "adjustment": "close",
                                 "stale": row["stale"], "delayed": row["delayed"], "demo": row["demo"]},
                                row["feed_source"], row["fetched"], row["stale"])
    return None


def market_details(config, row):
    flags = data.risk_flags(row)
    if flags:
        st.warning(" · ".join(flags))
    st.markdown("#### Trading activity")
    st.table([{"Metric": data.QUOTE_FIELDS[field], "Value": formatted(row[field])}
              for field in ("market_cap", "volume", "traded_value")])
    st.markdown("#### Financials and ownership")
    st.table([{"Metric": label, "Value": formatted(row[field])} for field, label in data.FUNDAMENTAL_FIELDS.items()])
    for field, title in (("fundamentals", "Financials"), ("ownership", "Shareholding")):
        st.caption(f"{title} source {formatted(row[field + '_source'])} · As of {display_time(row[field + '_as_of'])}")
    st.markdown("#### Exchange status")
    st.table([{"Status": label, "Value": formatted(row[field])} for field, label in data.STATUS_FIELDS.items()])
    st.caption(f"Source {formatted(row['status_source'])} · As of {display_time(row['status_as_of'])}")
    st.link_button(f"Check official {row['exchange']} notices", LOCATORS[row["exchange"]])
    with st.spinner("Loading adjusted closes…"):
        feed = data.adjusted_history(config, row["exchange"], row["id"]) if config else None
    share_price_chart(feed)


def share_price_chart(feed):
    st.markdown("#### Share-price chart")
    if feed and feed["data"] and feed["data"]["closes"]:
        values = feed["data"]
        adjusted = values["adjustment"] != "close"
        axis = "Adjusted close (₹)" if adjusted else "Daily close (₹)"
        frame = pd.Series(values["closes"], name=axis).sort_index()
        frame.index = pd.to_datetime(frame.index)
        history_row = values | {"stale": feed["stale"] or values["stale"] or data.stale(values["as_of"] or max(values["closes"]))}
        basis = {"total_return": "Adjusted for splits and distributions", "splits": "Split-adjusted",
                 "close": "Daily closing prices"}[values["adjustment"]]
        st.caption(f"{basis} · {feed['source']} · {labels(history_row)} · As of {display_time(values['as_of'] or max(values['closes']))}")
        if len(frame) > 1:
            st.line_chart(frame, y_label=axis)
        else:
            st.caption("One price point is available.")
            st.scatter_chart(frame, y_label=axis)
    else:
        st.info("Share-price history is unavailable for this listing.")


def comparison(config, rows):
    options = {listing_key(row): row for row in sorted(rows, key=listing_label)}
    selected = st.multiselect("Companies to compare", list(options), format_func=lambda key: listing_label(options[key]),
                              max_selections=5, placeholder="Search NSE and BSE companies")
    if len(selected) < 2:
        st.info("Select two to five listings to compare.")
        return
    companies = [options[key] for key in selected]
    fields = data.QUOTE_FIELDS | data.FUNDAMENTAL_FIELDS | data.STATUS_FIELDS
    measures = {listing_label(row): {label: formatted(row[field]) for field, label in fields.items()}
                | {"Last updated": display_time(row["as_of"]), "Feed": labels(row),
                   "Status source": formatted(row["status_source"]), "Status date": display_time(row["status_as_of"])}
                for row in companies}
    st.dataframe(pd.DataFrame(measures), width="stretch")
    if config and st.checkbox("Compare adjusted performance"):
        comparison_chart(config, companies)


def comparison_chart(config, companies):
    with st.spinner("Loading adjusted closes…"):
        feeds = [data.adjusted_history(config, row["exchange"], row["id"]) for row in companies]
    if any(not feed or not feed["data"] or not feed["data"]["closes"] for feed in feeds):
        st.info("Adjusted history is required for each selected listing.")
        return
    history = [feed["data"] for feed in feeds]
    if len({(item["adjustment"], item["demo"]) for item in history}) != 1:
        st.info("These histories use different adjustment or demo settings.")
        return
    frame = pd.DataFrame({listing_label(row): item["closes"] for row, item in zip(companies, history)}).dropna()
    if len(frame) < 2:
        st.info("The selected listings need at least two shared trading dates.")
        return
    frame.index = pd.to_datetime(frame.index)
    frame = frame.sort_index()
    for row, feed, item in zip(companies, feeds, history):
        state = item | {"stale": feed["stale"] or item["stale"] or data.stale(item["as_of"] or max(item["closes"]))}
        st.caption(f"{listing_label(row)} · {feed['source']} · {labels(state)} · As of {display_time(item['as_of'] or max(item['closes']))}")
    description = "Splits and distributions" if history[0]["adjustment"] == "total_return" else "Split-adjusted"
    st.caption(f"{description} · Performance indexed to 100 on the first shared trading day.")
    st.line_chart(frame.div(frame.iloc[0]).mul(100), y_label="Indexed performance")


def watchlist(owner, config):
    if not owner:
        st.info("Log in to view and manage your watchlist.")
        return
    if owner is SESSION_WATCHLIST:
        st.caption("This watchlist is available during the current app session.")
    watched = watch_entries(owner)
    if not watched:
        st.info("Your watchlist is empty. Add a listing from Company details.")
        return
    exchanges = sorted({"NSE" if item["symbol"].endswith(".NS") else "BSE" for item in watched})
    with st.spinner("Loading watchlist prices…"):
        rows = available_quotes(config, exchanges, owner)
    by_key = {listing_key(row): row for row in rows or []}
    st.dataframe([quote_row(by_key[item["symbol"]]) if item["symbol"] in by_key else
                  {"Company": item["name"], "Symbol": item["symbol"], "Exchange": "NSE" if item["symbol"].endswith(".NS") else "BSE",
                   **{label: "N/A" for label in data.QUOTE_FIELDS.values()}, "Last updated": "N/A", "Feed": "N/A",
                   "Fetched": "N/A", "Source": "N/A", "Risk flags": "N/A"} for item in watched],
                 hide_index=True, width="stretch")
    options = {item["symbol"]: item["name"] for item in watched}
    selected = st.selectbox("Listing to remove", list(options), index=None,
                            format_func=lambda key: f"{options[key]} ({key})")
    if st.button("Remove from watchlist", disabled=selected is None):
        if owner is SESSION_WATCHLIST:
            st.session_state.penny_session_watchlist.pop(selected)
        else:
            store.remove_watch(owner, selected)
        st.rerun()
    if owner is SESSION_WATCHLIST and selected:
        st.button("Open company details", on_click=open_company, args=(selected,))
