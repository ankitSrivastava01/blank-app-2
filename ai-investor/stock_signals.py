"""Screen NIFTY 50 companies using dated financial results and recent news."""

import json
import logging
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import ceil, floor

import pandas as pd
import streamlit as st

import investo_data
import investo_store
import penny_data
import yahoo_prices
from india_dashboard import NSE_RESULTS, company_press_headlines, show_headlines, statement_figures
from investo_analysis import sentiment
from investo_news import recent_news
from market_data import number
from penny_company import DISCLOSURE_TERMS, comparable_prior, company_bundle, growth, local_preview_enabled, value_text
from penny_ui import SESSION_WATCHLIST, add_listing_to_watchlist, display_time, watch_entries
from stock_recovery import matches_recovery, price_patterns

BUY = "Buy candidates"
SELL = "Sell or avoid candidates"
WEAK = "Weak results"
RECOVERY = "Business recoveries"
REBOUND = "Recent price recovery"
SALES = "Revenue growth"
PROFIT = "Profit and margin improvement"
CASH_FLOW = "Cash-flow improvement"
TURNAROUND = "Losses narrowed or turnaround"
GROWTH = "Business growth"
SIX_MONTHS = "Six months below −12%"
ONE_YEAR = "One year below 0%"
TWO_YEARS = "Two years below 0%"
ONE_MONTH = "One month above +5%"
ONE_DAY = "One day above 0%"
ABOVE_AVERAGE = "Above 20-day average"
MOMENTUM = "Latest recovery"
RECOVERY_DIRECTIONS = {"1y": -1, "6m": -1, "1m": 1, "1w": 1, "1d": 1}
BUSINESS_GROUPS = (GROWTH, BUY, SELL, RECOVERY, WEAK, SALES, PROFIT, CASH_FLOW, TURNAROUND)
PRICE_GROUPS = (MOMENTUM, REBOUND, SIX_MONTHS, ONE_YEAR, TWO_YEARS, ONE_MONTH, ONE_DAY, ABOVE_AVERAGE)
PERIOD_FILTERS = {SIX_MONTHS: "6m", ONE_YEAR: "1y", TWO_YEARS: "2y", ONE_MONTH: "1m", ONE_DAY: "1d"}
BUSINESS_TERMS = re.compile(r"\b(?:revenue|sales|profits?|earnings|results|margins?|loss(?:es)?|contracts?|"
                            r"orders?|default|fraud|auditor|regulatory|acquisition|guidance)\b", re.I)
MAX_QUARTER_AGE = 185
MODES = ("Business and news", "Price rebounds")
NEWS_TOPICS = {"Results", "Orders and order book", "Expansion", "Acquisition", "Products and services",
               "Management changes", "Debt", "Promoter pledge", "Auditor qualification", "Regulatory"}
LOG = logging.getLogger(__name__)


def quarter_signal(statements, today):
    rows = []
    for statement in statements:
        period = statement.get("Period ended")
        try:
            day = date.fromisoformat(period)
        except (TypeError, ValueError):
            continue
        if day <= today:
            revenue = number(statement.get("Total Revenue"))
            operating = number(statement.get("Operating Income"))
            margin = number(statement.get("Operating margin (%)"))
            if margin is None and revenue and revenue > 0 and operating is not None:
                margin = 100 * operating / revenue
            rows.append({"period_end": day.isoformat(), "basis": statement.get("basis", "Quarterly"),
                         "currency": statement.get("currency", "Issuer currency"),
                         "revenue": revenue, "profit": number(statement.get("Net Income")), "margin": margin,
                         "cash": number(statement.get("Operating Cash Flow"))})
    rows.sort(key=lambda row: (row["period_end"], row["basis"].casefold() == "consolidated"), reverse=True)
    if not rows or (today - date.fromisoformat(rows[0]["period_end"])).days > MAX_QUARTER_AGE:
        return None
    latest = rows[0]
    if latest["revenue"] is None and latest["profit"] is None:
        return None
    rows = [row for row in rows if (row["basis"], row["currency"]) == (latest["basis"], latest["currency"])]
    prior = comparable_prior(rows, latest, 1) or {}
    revenue_growth = growth(latest["revenue"], prior.get("revenue"))
    profit_growth = growth(latest["profit"], prior.get("profit"))
    sales_grew = isinstance(revenue_growth, (int, float)) and revenue_growth > 0
    positive = (sales_grew and (latest["profit"] or 0) > 0
                and (profit_growth == "Turnaround" or (profit_growth or 0) > 0))
    margin_delta = latest["margin"] - prior["margin"] if latest["margin"] is not None and prior.get("margin") is not None else None
    profit_improved = (isinstance(profit_growth, (int, float)) and profit_growth > 0
                       and margin_delta is not None and margin_delta >= 0)
    cash_delta = latest["cash"] - prior["cash"] if latest["cash"] is not None and prior.get("cash") is not None else None
    cash_improved = cash_delta is not None and cash_delta > 0 and (latest["profit"] or 0) > 0 and latest["cash"] >= latest["profit"]
    older_profit = prior.get("profit")
    loss = ("Loss to profit" if profit_growth == "Turnaround" else "Losses narrowed"
            if older_profit is not None and latest["profit"] is not None and older_profit < latest["profit"] < 0 else None)
    weak = weak_reasons(latest["profit"], revenue_growth, profit_growth)
    streak = 0
    previous_end = date.fromisoformat(latest["period_end"])
    for row in rows[1:]:
        end = date.fromisoformat(row["period_end"])
        if not 65 <= (previous_end - end).days <= 120:
            break
        earlier = comparable_prior(rows, row, 1) or {}
        profit, old_profit = row["profit"], earlier.get("profit")
        if profit is None or (profit > 0 and (old_profit is None or profit > old_profit)):
            break
        streak += 1
        previous_end = end
    patterns = [label for label, matched in ((GROWTH, positive), (SALES, sales_grew), (PROFIT, profit_improved),
                (CASH_FLOW, cash_improved), (TURNAROUND, loss)) if matched]
    return dict(period=latest["period_end"], basis="Quarterly", revenue_growth=revenue_growth,
                profit_growth=profit_growth, positive=positive, weak=weak, recovery=positive and streak >= 2,
                weak_quarters=streak, source="Yahoo Finance financial statements", patterns=patterns,
                margin_delta=margin_delta, cash_delta=cash_delta, loss=loss)


def weak_reasons(profit, revenue_growth, profit_growth):
    reasons = []
    if profit is not None and profit < 0:
        reasons.append("Reported a net loss")
    if isinstance(revenue_growth, (int, float)) and revenue_growth < 0:
        reasons.append("Revenue fell year over year")
    if isinstance(profit_growth, (int, float)) and profit_growth < 0:
        reasons.append("Profit fell year over year")
    return reasons


def saved_annual_signal(symbol, today):
    try:
        payload, fetched = investo_store.snapshot(f"fundamentals:{symbol}.NS")
    except (OSError, sqlite3.Error):
        return None
    if not payload or not fetched:
        return None
    try:
        fetched_day = datetime.fromisoformat(fetched).date()
        day = date.fromisoformat(payload["data"]["fiscal"])
    except (KeyError, TypeError, ValueError):
        return None
    if not 0 <= (today - fetched_day).days <= 30 or not 0 <= (today - day).days <= 450:
        return None
    metrics = payload["data"]["metrics"]
    revenue_growth = number(metrics.get("Revenue growth (%)"))
    profit_growth = number(metrics.get("Profit growth (%)"))
    weak = weak_reasons(number(metrics.get("Net profit (annual)")), revenue_growth, profit_growth)
    patterns = [GROWTH] if (revenue_growth or 0) > 0 and (profit_growth or 0) > 0 else []
    return dict(period=day.isoformat(), basis="Saved annual", revenue_growth=revenue_growth, profit_growth=profit_growth,
                positive=False, weak=weak, recovery=False, weak_quarters=0, source=payload["source"],
                updated=fetched, stale=True, patterns=patterns)


def business_news(company, bundle=None):
    if bundle is None:
        stock = {"Company": company["name"], "Symbol": company["symbol"]}
        news = recent_news(company_press_headlines(stock) or [])
    else:
        stories = []
        for section in ("media", "disclosures"):
            for item in bundle.get(section, []):
                published = datetime.fromisoformat(item["published"])
                publisher = item["publisher"] + (" · Company disclosure" if section == "disclosures" else "")
                stories.append((item["title"], publisher,
                                published if published.tzinfo else published.replace(tzinfo=investo_data.IST), item["url"]))
        news = recent_news(stories)
    return headline_evidence(news)


def headline_evidence(news):
    observed = [(story, sentiment(story[0])) for story in news if BUSINESS_TERMS.search(story[0])]
    tones = {tone for _, tone in observed} - {"Neutral"}
    tone = next(iter(tones)) if len(tones) == 1 else "Mixed" if tones else "Neutral" if observed else "N/A"
    return tone, [(title, publisher, published.isoformat(), url) for (title, publisher, published, url), _ in observed]


def company_quarter(company, today, config=None):
    symbol = company["symbol"]
    if config:
        feed = company_bundle(config, company.get("exchange", "NSE"), company.get("id", symbol)) or {}
        bundle = feed.get("data") or {}
        statements = [{"Period ended": row["period_end"], "Total Revenue": row["revenue"], "Net Income": row["net_profit"],
                       "currency": row["currency"], "basis": row["basis"],
                       "Operating margin (%)": row["operating_margin_pct"], "Operating Cash Flow": row["operating_cash_flow"]}
                      for row in bundle.get("quarterly", [])]
        current = quarter_signal(statements, today)
        if current:
            current.update(source=feed["source"], updated=feed["fetched"], stale=feed["stale"])
        return current, bundle
    current = quarter_signal(statement_figures(symbol, "quarterly"), today)
    if current:
        try:
            _, current["updated"] = investo_store.snapshot(f"ai-investor:statements:{symbol}:quarterly")
        except (OSError, sqlite3.Error):
            pass
    return current, None


def business_signal(company, today, config=None):
    symbol = company["symbol"]
    current, bundle = company_quarter(company, today, config)
    if current is None and not config:
        current = saved_annual_signal(symbol, today)
    if current is None:
        return None
    tone, stories = business_news(company, bundle) if current["positive"] or current["weak"] else ("N/A", [])
    return classify_business(company, current, tone, stories)


def classify_business(company, current, tone, stories):
    groups = list(current.get("patterns", []))
    if current["positive"] and tone == "Positive":
        groups.append(BUY)
    if current["basis"] == "Quarterly" and current["weak"] and tone == "Negative":
        groups.append(SELL)
    if current["weak"]:
        groups.append(WEAK)
    if current["recovery"]:
        groups.append(RECOVERY)
    if current["positive"]:
        reason = "Revenue and profit improved year over year"
        if current["recovery"]:
            reason += f" after {current['weak_quarters']} weak quarters"
    else:
        reason = " · ".join(current["weak"])
    if current.get("loss"):
        reason = f"{current['loss']} · {reason}" if reason else current["loss"]
    if not reason:
        reason = " · ".join(current.get("patterns", []))
    return company | current | {"groups": groups, "tone": tone, "stories": stories, "reason": reason}


def noteworthy_news(bundle, today):
    items = []
    for section in ("disclosures", "media"):
        for item in bundle.get(section, []):
            published = datetime.fromisoformat(item["published"]).date()
            if not 0 <= (today - published).days <= 7:
                continue
            topic = item.get("topic") or next((name for name, pattern in DISCLOSURE_TERMS.items()
                                                if re.search(pattern, item["title"], re.I)), None)
            if topic in NEWS_TOPICS and not any(existing["url"] == item["url"] for existing in items):
                kind = "Company disclosure" if section == "disclosures" else "Media"
                items.append(item | {"kind": kind, "topic": topic})
    return items[:6]


def cached_price_feeds(today):
    with investo_store.database() as db:
        stored = db.execute("""SELECT name, payload, fetched FROM snapshots
                               WHERE name LIKE 'directory:NSE:%' OR name = 'directory:BSE' OR name LIKE 'history:%.NS'
                                  OR name LIKE 'history:%.BO'""").fetchall()
    directory = {}
    for row in stored:
        if row["name"].startswith("directory:"):
            for item in json.loads(row["payload"])["data"]:
                directory.setdefault(item["ticker"], item)
    feeds = {exchange: {"data": []} for exchange in penny_data.EXCHANGES}
    for row in stored:
        ticker = row["name"].removeprefix("history:")
        if not row["name"].startswith("history:") or ticker not in directory:
            continue
        if (today - datetime.fromisoformat(row["fetched"]).date()).days not in range(15):
            continue
        payload = json.loads(row["payload"])
        closes = {bar["Date"]: price for bar in payload["data"] if (price := number(bar["Close"])) and price > 0}
        if not closes:
            continue
        listing = directory[ticker]
        exchange = listing["exchange"]
        session = max(closes)
        feeds[exchange]["data"].append({
            "id": ticker.rsplit(".", 1)[0], "symbol": listing["symbol"], "name": listing["name"], "exchange": exchange,
            "session": session, "recent_adjusted_closes": closes, "recent_volume": {
                bar["Date"]: number(bar["Volume"]) for bar in payload["data"]},
            "feed_source": payload["source"], "fetched": row["fetched"], "provider_stale": True,
            "price_basis": "Saved daily close", "price": closes[session], "isin": listing["isin"],
        })
    return feeds


def price_groups(metrics):
    returns = metrics["returns"]
    checks = {REBOUND: matches_recovery(metrics, 0, 0, False, False), SIX_MONTHS: returns.get("6m", 0) < -12,
              ONE_YEAR: returns.get("1y", 0) < 0, TWO_YEARS: returns.get("2y", 0) < 0,
              ONE_MONTH: returns.get("1m", 0) > 5, ONE_DAY: returns.get("1d", 0) > 0,
              ABOVE_AVERAGE: metrics["above_sma20"]}
    return [group for group, matched in checks.items() if matched]


def expected_close_session(now):
    # Allow time for the end-of-day release before expecting that weekday's report.
    day = now.date()
    if now.hour < 17:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def recovery_screen(config, now, business):
    today = now.date()
    expected_session = expected_close_session(now)
    candidates, coverage = [], {}
    cached = cached_price_feeds(today) if not config else {}
    for exchange in penny_data.EXCHANGES:
        feed = penny_data.listings(config, exchange) if config else cached[exchange]
        listings = feed["data"] or []
        periods = dict.fromkeys(penny_data.RETURN_PERIODS, 0)
        covered = 0
        momentum_covered = 0
        for listing in listings:
            metrics = price_patterns(listing, today, cached_close=not config)
            if metrics is None:
                continue
            covered += 1
            for period in metrics["returns"]:
                periods[period] += 1
            groups = price_groups(metrics)
            stale = feed.get("stale") or listing.get("provider_stale")
            returns = metrics["returns"]
            if (config and not stale and metrics["session"] == expected_session
                    and listing.get("market_status") in ("Closed", "Final report")
                    and RECOVERY_DIRECTIONS.keys() <= returns.keys()):
                momentum_covered += 1
                if all(returns[period] * direction > 0 for period, direction in RECOVERY_DIRECTIONS.items()):
                    groups.append(MOMENTUM)
            if not groups:
                continue
            company = {key: listing[key] for key in ("id", "symbol", "name", "exchange")}
            candidates.append(company | metrics | {"period": metrics["session"], "groups": groups,
                              "price": listing.get("price"), "sector": listing.get("sector"), "isin": listing.get("isin"),
                              "source": feed.get("source") or listing["feed_source"],
                              "updated": feed.get("fetched") or listing.get("fetched"),
                              "basis": listing.get("price_basis", "Adjusted close"),
                              "stale": stale, "news": [], "report": None})
        coverage[exchange] = {"reported": len(listings), "covered": covered, "periods": periods,
                              "momentum_covered": momentum_covered}

    if not config:
        by_symbol = {row["symbol"]: row for row in business}
        for row in candidates:
            report = by_symbol.get(row["symbol"]) if row["exchange"] == "NSE" else None
            row["report"] = report
            if report:
                row["news"] = [{"title": title, "publisher": publisher, "published": published, "url": url,
                                "kind": "Media", "topic": "Business headline"}
                               for title, publisher, published, url in report["stories"] if BUSINESS_TERMS.search(title)]
        return candidates, coverage

    shortlist = {recovery_key(row): row for category in PRICE_GROUPS for row in ranked_rows(candidates, category)[:25]}
    def evidence(row):
        report, bundle = company_quarter(row, today, config)
        return row | {"report": report, "news": noteworthy_news(bundle, today)}

    with ThreadPoolExecutor(max_workers=3) as pool:
        enriched = {recovery_key(row): row for row in pool.map(evidence, shortlist.values())}
    return [enriched.get(recovery_key(row), row) for row in candidates], coverage


def run_business_screen(companies, today, config):
    with ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(lambda company: business_signal(company, today, config), companies))
    return [row for row in records if row is not None]


def scan_key(config):
    scope = sha256(repr(config).encode()).hexdigest()[:24]
    return f"top-screens:v5:{scope}"


@st.cache_data(ttl=10, max_entries=100, show_spinner=False)
def read_saved_screen(key):
    return investo_store.snapshot(key)


def saved_screens(config):
    try:
        payload, _ = read_saved_screen(scan_key(config))
        return payload
    except (OSError, sqlite3.Error, ValueError):
        LOG.warning("Could not read a saved top-stock screen.")
    return None


def cached_universe():
    try:
        payload, fetched = investo_store.snapshot("nifty_members")
        if payload and fetched and datetime.now(timezone.utc) - datetime.fromisoformat(fetched) < timedelta(days=30):
            return payload | {"fetched": fetched, "stale": True}
    except (OSError, sqlite3.Error, ValueError):
        LOG.warning("Could not read saved NIFTY 50 constituents.")
    return None


def cached_business(company, today):
    symbol = company["symbol"]
    quarters, fetched = investo_store.snapshot(f"ai-investor:statements:{symbol}:quarterly")
    current = quarter_signal(quarters or [], today)
    if current:
        current.update(updated=fetched, stale=True)
    else:
        current = saved_annual_signal(symbol, today)
    if current is None:
        return None

    name = investo_data.company_key(company["name"])
    payload, _ = investo_store.snapshot(f"news:{name}")
    stories = []
    for item in (payload or {}).get("data") or []:
        headline = item["title"].removesuffix(f" - {item['publisher']}")
        matches_company = name and f" {name} " in f" {investo_data.company_key(headline)} "
        if not (matches_company or re.search(rf"(?<!\w){re.escape(symbol)}(?!\w)", headline)):
            continue
        published = penny_data.as_of(item.get("published"))
        if published:
            day = datetime.fromisoformat(published)
            stories.append((headline, item["publisher"], day if day.tzinfo else day.replace(tzinfo=investo_data.IST),
                            item["url"]))
    return classify_business(company, current, *headline_evidence(recent_news(stories)))


def has_verified_recovery(report):
    return bool(report and report.get("expected_session") and MOMENTUM in report.get("rankings", {})
                and any(group.get("momentum_covered") for group in report.get("coverage", {}).values()))


def verified_recovery_report(report):
    if has_verified_recovery(report):
        return report
    return (report or {}).get("previous_recovery")


def precompute_screens(universe, config):
    companies = universe["data"] or []
    now = datetime.now(investo_data.IST)
    today = now.date()
    previous = saved_screens(config) or {}
    unchanged_universe = previous.get("universe", {}).get("data") == universe["data"]
    screens = {}
    for mode in MODES:
        coverage = {}
        if mode == MODES[1]:
            records, coverage = recovery_screen(config, now, screens[MODES[0]]["records"])
        elif config:
            records = run_business_screen(companies, today, config)
        else:
            records = [row for company in companies if (row := cached_business(company, today)) is not None]
        prior = previous.get("screens", {}).get(mode)
        usable = records or any(group["covered"] for group in coverage.values())
        if config and unchanged_universe and not usable and prior and prior["records"]:
            screens[mode] = prior
            continue
        categories = BUSINESS_GROUPS if mode == MODES[0] else PRICE_GROUPS
        identify = recovery_key if mode == MODES[1] else lambda row: row["symbol"]
        screens[mode] = {"records": records, "updated": datetime.now(timezone.utc).isoformat(), "cached_only": not config,
                         "coverage": coverage, "expected_session": expected_close_session(now),
                         "rankings": {category: [identify(row) for row in ranked_rows(records, category)]
                                      for category in categories}}
        if config and mode == MODES[1] and not has_verified_recovery(screens[mode]):
            verified = verified_recovery_report(prior)
            if verified:
                screens[mode]["previous_recovery"] = {
                    key: verified[key] for key in ("updated", "cached_only", "coverage", "expected_session")
                } | {
                    "records": [row for row in verified["records"] if MOMENTUM in row["groups"]],
                    "rankings": {MOMENTUM: verified["rankings"][MOMENTUM]},
                }
    key = scan_key(config)
    payload, _ = investo_store.snapshot(key, {"universe": universe, "screens": screens})
    read_saved_screen.clear(key)
    return payload


def ranked_rows(records, category):
    def score(row):
        if category == MOMENTUM:
            return (-row["returns"]["1m"], -row["returns"]["1d"], recovery_key(row))
        if category == REBOUND:
            return (-row["returns"]["1m"], row["returns"]["6m"], recovery_key(row))
        if category == ABOVE_AVERAGE:
            return (-(row["closes"][row["session"]] / row["sma20"] - 1), recovery_key(row))
        if category in PERIOD_FILTERS:
            period = PERIOD_FILTERS[category]
            direction = -1 if period in ("1m", "1d") else 1
            return (direction * row["returns"][period], recovery_key(row))
        profit = row["profit_growth"]
        if category == GROWTH:
            increase = min(row["revenue_growth"], profit) if isinstance(profit, (int, float)) else row["revenue_growth"]
            return (row["basis"] != "Quarterly", -increase, row["symbol"])
        if category in (BUY, RECOVERY):
            return (not row["recovery"], profit != "Turnaround", -(row["revenue_growth"] or 0), row["symbol"])
        revenue = row["revenue_growth"]
        return (row["basis"] != "Quarterly", -len(row["weak"]),
                profit if isinstance(profit, (int, float)) else 0,
                revenue if isinstance(revenue, (int, float)) else 0, row["symbol"])

    return sorted((row for row in records if category in row["groups"]), key=score)


def recovery_key(row):
    return f"{row['exchange']}:{row['id']}"


def show_signal_screen(snapshot, *, licensed=False):
    screens = (MOMENTUM, REBOUND, SIX_MONTHS, ONE_YEAR, TWO_YEARS, GROWTH, ONE_MONTH, ONE_DAY, ABOVE_AVERAGE,
               *(group for group in BUSINESS_GROUPS if group != GROWTH))
    category = st.selectbox("Screen", screens)
    mode = MODES[1] if category in PRICE_GROUPS else MODES[0]
    report = (snapshot or {}).get("screens", {}).get(mode)
    if category == MOMENTUM:
        expected_session = expected_close_session(datetime.now(investo_data.IST))
        st.caption("1Y < 0% · 6M < 0% · 1M > 0% · 1W > 0% · 1D > 0%")
        if not licensed and yahoo_prices.enabled():
            from market_research import show_market_research
            if show_market_research(expected_session):
                return
        report = verified_recovery_report(report)
        session = (report or {}).get("expected_session")
        if not session or session > expected_session:
            if not licensed:
                if yahoo_prices.enabled():
                    st.info(f"Waiting for Yahoo Finance closing history through {expected_session}. "
                            "The app retries automatically.")
                else:
                    st.info("Daily rankings are unavailable until the server has an approved price source.")
                return
            st.info(f"No verified closing data is available for {expected_session}.")
            return
        if session < expected_session:
            st.warning(f"Awaiting verified closing data for {expected_session}. Showing saved results from {session} (stale).")
        else:
            st.caption(f"Closing session {session}")
    if report is None:
        st.info("No precomputed results are available yet.")
        return
    st.caption(f"Precomputed {display_time(report['updated'])}")
    if mode == MODES[1]:
        show_price_report(report, category)
        return
    show_business_report(report, category, len(snapshot["universe"]["data"] or []))


def show_business_report(report, category, count):
    records = report["records"]
    quarterly = sum(row["basis"] == "Quarterly" for row in records)
    headline_count = sum(bool(row["stories"]) for row in records)
    coverage = (f"Usable data for {len(records)} of {count} NIFTY 50 stocks · {headline_count} with matching business headlines"
                f" · {quarterly} recent quarterly reports")
    st.caption(coverage)
    by_symbol = {row["symbol"]: row for row in records}
    rows = [by_symbol[symbol] for symbol in report["rankings"].get(category, [])]
    if not rows:
        st.info("No companies met these rules with the available data.")
        return
    display = []
    for row in rows:
        item = {"Company": row["name"], "Symbol": row["symbol"], "Evidence": row["reason"],
                "Period ended": row["period"], "Basis": row["basis"], "News tone": row["tone"], "Source": row["source"]}
        if row.get("updated"):
            item["Source updated"] = display_time(row["updated"])
        if row.get("stale"):
            item["Data status"] = "Cached fallback"
        item.update({"Revenue YoY (%)": value_text(row["revenue_growth"]), "Profit YoY (%)": value_text(row["profit_growth"]),
                     "Operating margin change (pp)": value_text(row.get("margin_delta")),
                     "Operating cash-flow change": value_text(row.get("cash_delta"))})
        display.append(item)
    selected = st.dataframe(display, hide_index=True, width="stretch", on_select="rerun",
                            selection_mode="single-row", key=f"top_results:{category}").selection.rows
    if selected and selected[0] < len(rows):
        row = rows[selected[0]]
        st.subheader(row["name"])
        st.link_button("NSE financial results", NSE_RESULTS)
        if not row["stories"]:
            st.caption("No matching recent business headlines.")
        for title, publisher, published, link in row["stories"][:5]:
            st.text(title)
            st.caption(f"{publisher} · {display_time(published)}")
            st.link_button("Open headline", link)
        watch_button(row | {"exchange": "NSE", "id": row["symbol"]})


def price_sector_rows(rows, key, *, currency="₹"):
    if not rows:
        return []
    sectors = (investo_data.nifty_industries()["data"] or {}) if currency == "₹" else {}
    rows = [row | {"sector": row.get("sector") or sectors.get(row.get("isin"))} for row in rows]
    known = sorted({row["sector"] for row in rows if row["sector"]}, key=str.casefold)
    sector_options = ["All sectors", *known]
    sector_help = None
    if any(not row["sector"] for row in rows):
        sector_options.append("Sector unavailable")
        classified = sum(bool(row["sector"]) for row in rows)
        sector_help = f"Sector data available for {classified:,} of {len(rows):,} listings."

    steps = set(range(0, 501, 5))
    for row in rows:
        price = row.get("price")
        if price is not None:
            steps.update((5 * floor(price / 5), 5 * ceil(price / 5)))
    prices = sorted(steps)
    with st.container(border=True, key="quote_filters"):
        controls = st.columns([1.4, 1, 1])
        sector = controls[0].selectbox("Sector", sector_options, key=f"{key}:sector", help=sector_help)
        minimum = controls[1].selectbox("Minimum price", prices, key=f"{key}:min", accept_new_options=True,
                                        format_func=lambda value: f"{currency}{value}", help=f"Enter a multiple of {currency}5.")
        maximum = controls[2].selectbox("Maximum price", [None, *prices], key=f"{key}:max", accept_new_options=True,
                                        format_func=lambda value: "No limit" if value is None else f"{currency}{value}",
                                        help=f"Enter a multiple of {currency}5.")
    try:
        minimum = price_limit(minimum, currency) or 0
        maximum = price_limit(maximum, currency)
    except ValueError:
        st.error(f"Enter a non-negative multiple of {currency}5.")
        return []
    if maximum is not None and maximum < minimum:
        st.error("Maximum price must be at least the minimum price.")
        return []
    return [
        row for row in rows
        if (sector == "All sectors" or sector == (row["sector"] or "Sector unavailable"))
        and ((minimum == 0 and maximum is None)
             or (row.get("price") is not None and row["price"] >= minimum
                 and (maximum is None or row["price"] <= maximum)))
    ]


def price_limit(value, currency="₹"):
    if value is None:
        return None
    amount = int(str(value).strip().removeprefix(currency).replace(",", ""))
    if amount < 0 or amount % 5:
        raise ValueError("Invalid price")
    return amount


def show_price_report(report, category):
    if category == MOMENTUM:
        if not report["cached_only"]:
            for exchange, counts in report["coverage"].items():
                st.caption(f"{exchange} · {counts.get('momentum_covered', 0):,} of {counts['reported']:,} feed listings with all five returns for this session")
        if not any(group.get("momentum_covered") for group in report["coverage"].values()):
            st.info("No verified closing data with all five returns is available for this session.")
            return
    elif report["cached_only"]:
        if not local_preview_enabled():
            st.info("Market coverage is unavailable from the configured feed.")
            return
        st.caption("Historical preview using saved daily closing prices. Dividend adjustments are unavailable.")
    if category != MOMENTUM:
        for exchange, counts in report["coverage"].items():
            st.caption(f"{exchange} · {counts['covered']:,} of {counts['reported']:,} listings with usable saved price data")
    if not any(group["covered"] for group in report["coverage"].values()):
        st.info("No verified price history was available when this screen was calculated.")
        return
    by_key = {recovery_key(row): row for row in report["records"]}
    rows = [by_key[key] for key in report["rankings"].get(category, [])]
    if category == REBOUND:
        with st.expander("Recovery filters"):
            columns = st.columns(2)
            six = columns[0].number_input("Six-month return below (%)", min_value=-100.0, max_value=0.0, value=-12.0, step=1.0)
            month = columns[1].number_input("One-month return above (%)", min_value=0.0, value=5.0, step=1.0)
            above = st.checkbox("Above 20-day moving average", value=True)
            confirm = st.checkbox("Also require a negative year and a positive week and day")
            news_only = st.checkbox("With noteworthy news")
        rows = [row for row in rows if matches_recovery(row, six, month, above, confirm) and (not news_only or row["news"])]
    rows = price_sector_rows(rows, f"top:{category}")
    if not rows:
        period = PERIOD_FILTERS.get(category)
        if period and not any(group["periods"][period] for group in report["coverage"].values()):
            st.info("No saved price history covers this period.")
        else:
            st.info("No precalculated listings match these filters.")
        return
    st.caption(f"{len(rows):,} matches")
    page_size = 25
    if len(rows) > page_size:
        page = st.number_input("Results page", min_value=1, max_value=(len(rows) + page_size - 1) // page_size,
                               value=1, key=f"top_page:{category}")
    else:
        page = 1
    start = (page - 1) * page_size
    rows = rows[start:start + page_size]
    selection_key = sha256(repr([recovery_key(row) for row in rows]).encode()).hexdigest()[:16]
    selected = st.dataframe([{"Company": row["name"], "Symbol": row["symbol"], "Exchange": row["exchange"],
                   "Sector": row["sector"] or "N/A", "Price (₹)": row.get("price"), "Session": row["period"],
                   **{f"{period.upper()} (%)": value_text(row["returns"].get(period)) for period in penny_data.RETURN_PERIODS},
                   "Volume": value_text(row["volume"]), "Volume vs 20 sessions (×)": value_text(row["volume_ratio"]),
                   "Pattern": " · ".join(label for label, matched in (("Gradual recovery", row["gradual"]),
                                                                       ("Breakout", row["breakout"])) if matched) or "—",
                   "Noteworthy headlines": len(row["news"]), "Source": row["source"],
                   "Source updated": display_time(row["updated"])} for row in rows], hide_index=True, width="stretch",
                   on_select="rerun", selection_mode="single-row", key=f"top_results:{category}:{page}:{selection_key}").selection.rows
    if not selected or selected[0] >= len(rows):
        return
    row = rows[selected[0]]
    st.subheader(row["name"])
    watch_button(row)
    chart = pd.Series(row["closes"], name=f"{row['basis']} (₹)").sort_index()
    chart.index = pd.to_datetime(chart.index)
    if len(chart) > 1:
        st.line_chart(chart)
    else:
        st.scatter_chart(chart)
    if row["sma20"] is not None:
        st.caption(f"20-day moving average ₹{row['sma20']:,.2f}")
    if row["stale"]:
        st.caption("Cached price data")
    recent = row["report"]
    if recent:
        st.caption(f"{recent['basis']} · Period ended {recent['period']} · {recent['source']} · Updated {display_time(recent.get('updated'))}")
        st.text(f"Revenue YoY (%) {value_text(recent['revenue_growth'])} · Profit YoY (%) {value_text(recent['profit_growth'])}")
    else:
        st.caption("Comparable financial results are unavailable.")
    if not row["news"]:
        st.caption("No noteworthy headlines were found in the supplied news.")
    for item in row["news"]:
        st.text(item["title"])
        st.caption(f"{item['kind']} · {item['topic']} · {item['publisher']} · {display_time(item['published'])}")
        st.link_button("Open source", item["url"])
    if category == MOMENTUM:
        show_recent_company_news(row)


def show_recent_company_news(row):
    st.markdown("#### Recent company news")
    headlines = company_press_headlines({"Company": row["name"], "Symbol": row["symbol"],
                                        "Exchange": row["exchange"]})
    show_headlines(headlines[:4] if headlines is not None else None,
                   "No matching news headlines from the past seven days.")


def watch_button(row):
    ticker = f"{row['id']}.{'NS' if row['exchange'] == 'NSE' else 'BO'}"
    watched = any(item["symbol"] == ticker for item in watch_entries(SESSION_WATCHLIST))
    if st.button("In watchlist" if watched else "Add to watchlist", disabled=watched):
        add_listing_to_watchlist(SESSION_WATCHLIST, row)
        st.rerun()
