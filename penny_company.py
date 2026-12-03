"""Sourced company research for NSE and BSE penny-stock listings."""

import os
import re
import json
from datetime import date, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlencode, urlsplit

import pandas as pd
import streamlit as st

import penny_data as market
import investo_store as store

FINANCIALS = {
    "revenue": "Revenue", "net_profit": "Net profit", "operating_margin_pct": "Operating margin (%)",
    "operating_cash_flow": "Operating cash flow", "total_debt": "Debt", "roe_pct": "ROE (%)", "roce_pct": "ROCE (%)",
}
TOPICS = ("Results", "Orders and order book", "Expansion", "Acquisition", "Products and services",
          "Management changes", "Debt", "Promoter pledge", "Auditor qualification", "Regulatory")
STAGES = ("Announced", "In progress", "Completed", "Reported", "Withdrawn")
DISCLOSURE_TERMS = {
    "Results": r"financial results|quarterly results",
    "Orders and order book": r"work order|purchase order|order book|award of contract|letter of award",
    "Expansion": r"capacity expansion|plant expansion|new facility|commissioning of",
    "Acquisition": r"\bacquisitions?\b|\bmergers?\b",
    "Products and services": r"product launch|launch of (?:a )?new product",
    "Management changes": r"(?:appointment|resignation) of (?:a |the )?(?:director|chief executive|chief financial officer)",
    "Debt": r"credit rating|debt restructuring|loan repayment|borrowing",
    "Promoter pledge": r"pledge of shares|promoter pledge|release of pledge",
    "Regulatory": r"regulatory action|regulatory notice|sebi order|show cause notice",
}
EXCHANGE_LINKS = {
    "NSE": {
        "Announcements": market.data.NSE_FILINGS,
        "Financial results": market.data.NSE_RESULTS,
        "Shareholding patterns": "https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern",
    },
    "BSE": {
        "Announcements": market.data.BSE_FILINGS,
        "Financial results": market.data.BSE_RESULTS,
        "Shareholding patterns": "https://www.bseindia.com/corporates/ShareholdingPattern.aspx",
    },
}


def text(value, limit=200):
    return (value.strip()[:limit] or None) if isinstance(value, str) else None


def website(value):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return None
    try:
        link = urlsplit(value)
        return value if link.scheme == "https" and link.hostname and not link.username and not link.password else None
    except ValueError:
        return None


def date_text(value):
    value = market.as_of(value)
    if not value:
        return "N/A"
    return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M IST" if "T" in value else "%d %b %Y")


def value_text(value):
    return "N/A" if value is None else f"{value:,.2f}" if isinstance(value, (int, float)) else str(value)


def valid_period(value):
    try:
        day = date.fromisoformat(value)
        return day if day <= datetime.now(market.data.IST).date() else None
    except (TypeError, ValueError):
        return None


def statement_rows(records):
    rows = {}
    for record in records if isinstance(records, list) else []:
        if not isinstance(record, dict):
            continue
        day = valid_period(record.get("period_end"))
        currency = text(record.get("currency"))
        basis = text(record.get("basis"))
        source = text(record.get("source"))
        if not day or not currency or not re.fullmatch(r"[A-Za-z]{3}", currency) or not basis or not source:
            continue
        update = market.as_of(record.get("updated_at"))
        values = {field: market.row_number(record.get(field)) for field in (*FINANCIALS, "operating_profit")}
        if values["operating_margin_pct"] is None and (values["revenue"] or 0) > 0 and values["operating_profit"] is not None:
            values["operating_margin_pct"] = 100 * values["operating_profit"] / values["revenue"]
        row = values | dict(period_end=day.isoformat(), currency=currency.upper(), basis=basis,
                            source=source, updated_at=update, url=website(record.get("url")))
        key = (row["period_end"], row["currency"], basis)
        if key not in rows or (update or "") > (rows[key]["updated_at"] or ""):
            rows[key] = row
    return sorted(rows.values(), key=lambda row: row["period_end"], reverse=True)


def comparable_prior(rows, ending, years):
    day = date.fromisoformat(ending["period_end"])
    try:
        target = day.replace(year=day.year - years)
    except ValueError:
        target = day.replace(year=day.year - years, day=28)
    candidates = [row for row in rows if (row["currency"], row["basis"]) == (ending["currency"], ending["basis"])
                  and abs((date.fromisoformat(row["period_end"]) - target).days) <= 15]
    return min(candidates, key=lambda row: abs((date.fromisoformat(row["period_end"]) - target).days), default=None)


def growth(current, previous, years=None):
    if current is None or previous is None:
        return None
    if previous < 0 < current:
        return "Turnaround"
    if previous <= 0 or (years and current <= 0):
        return None
    return 100 * ((current / previous) ** (1 / years) - 1) if years else 100 * (current / previous - 1)


def sources_for(exchange, symbol, company):
    for label, url in EXCHANGE_LINKS[exchange].items():
        st.link_button(f"{exchange} {label.lower()}", url)
    search = urlencode({"q": f'"{company}" "{symbol}" {exchange}', "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    st.link_button("Find media coverage", f"https://news.google.com/search?{search}")


def normalize_events(items, *, media=False):
    unique = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        title, publisher = text(item.get("title"), 300), text(item.get("publisher"))
        published, link = market.as_of(item.get("published")), website(item.get("url"))
        if not (title and publisher and published and link and valid_period(published[:10])):
            continue
        if media and urlsplit(link).hostname == "news.google.com":
            continue
        topic, stage = item.get("topic"), item.get("stage")
        unique.setdefault((link, title, published), {
            "title": title, "publisher": publisher, "published": published, "url": link,
            "topic": topic if topic in TOPICS else None, "stage": stage if stage in STAGES else None,
            "summary": None if media else text(item.get("summary"), 500),
        })
    return sorted(unique.values(), key=lambda item: item["published"], reverse=True)[:40]


@st.cache_data(ttl=900, max_entries=200, show_spinner=False)
def company_bundle(config, exchange, identifier):
    if not config or config[0] != "licensed":
        return None
    _, url, provider = config
    cache_id = sha256(url.encode()).hexdigest()[:24]

    def load():
        raw = market.licensed_json(url, "company", {"exchange": exchange, "id": identifier})
        if not isinstance(raw, dict) or raw.get("exchange") != exchange or raw.get("id") != identifier:
            raise ValueError("Company response did not match the requested listing")
        profile = raw.get("profile")
        statements = raw.get("statements")
        statements = statements if isinstance(statements, dict) else {}
        return {
            "profile": profile if isinstance(profile, dict) else {},
            "annual": statement_rows(statements.get("annual")),
            "quarterly": statement_rows(statements.get("quarterly")),
            "media": normalize_events(raw.get("media"), media=True),
            "disclosures": normalize_events(raw.get("disclosures")),
        }

    return market.data.last_good(f"penny:company:{cache_id}:{exchange}:{identifier}", [(provider, load)], 3)


@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def company_directory(exchange):
    feeds, _ = market.data.directory(exchange)
    rows = {}
    for feed in feeds:
        for item in feed["data"] or []:
            identifier = item["symbol"] if exchange == "NSE" else item["code"]
            rows.setdefault(identifier, dict(
                exchange=exchange, id=identifier, symbol=item["symbol"], name=item["name"],
                isin=item["isin"], feed_source=feed["source"], fetched=feed["fetched"], as_of=None,
                stale=feed["stale"], delayed=False, demo=False,
                **dict.fromkeys((*market.QUOTE_FIELDS, *market.FUNDAMENTAL_FIELDS, *market.STATUS_FIELDS)),
            ))
    return list(rows.values())


def local_preview_enabled():
    return (st.get_option("server.address") in ("127.0.0.1", "::1", "localhost")
            and os.getenv("RENDER", "").lower() != "true")


def recent_snapshot(stamp, days):
    stamp = market.as_of(stamp)
    if not stamp:
        return False
    age = datetime.now(market.data.IST).date() - date.fromisoformat(stamp[:10])
    return timedelta() <= age <= timedelta(days=days)


@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def saved_quotes(exchange):
    directory = {row["id"]: row for row in company_directory(exchange)}
    if exchange == "NSE":
        payload, fetched = store.snapshot("nse_ranked_prices")
        if not payload or not recent_snapshot(fetched, 7) or not recent_snapshot(payload["data"]["date"], 7):
            payload = market.data.nse_ranked_prices()
            fetched = payload["fetched"]
        report = payload["data"]
        if not report or not recent_snapshot(report["date"], 7):
            return []
        records = [(identifier, {"price": row["close"], "change_pct": row["change"], "as_of": report["date"]},
                    payload["source"], fetched) for identifier, row in report["rows"].items()]
    else:
        records = saved_bse_closes()
    rows = []
    for identifier, quote, source, fetched in records:
        if identifier not in directory:
            continue
        raw = directory[identifier] | quote | {"delayed": True, "stale": True}
        listing = market.normalize_listing(raw, exchange)
        if listing and listing["price"] is not None and listing["price"] > 0:
            rows.append(listing | {"feed_source": source, "fetched": fetched, "stale": True, "saved_preview": True})
    return rows


def saved_bse_closes():
    with store.database() as db:
        records = db.execute("SELECT name, payload, fetched FROM snapshots WHERE name LIKE 'history:%.BO'").fetchall()
    quotes = []
    for record in records:
        if not recent_snapshot(record["fetched"], 14):
            continue
        snapshot = json.loads(record["payload"])
        history = snapshot["data"]
        if not history or not recent_snapshot(history[-1]["Date"], 14):
            continue
        latest = history[-1]
        ticker = record["name"].removeprefix("history:").removesuffix(".BO")
        prior = history[-2]["Close"] if len(history) > 1 else None
        quotes.append((ticker, {"price": latest["Close"], "previous_close": prior, "volume": latest["Volume"],
                                "as_of": latest["Date"]}, snapshot["source"], record["fetched"]))
    return quotes


def saved_company(listing):
    suffix = "NS" if listing["exchange"] == "NSE" else "BO"
    payload, fetched = store.snapshot(f"fundamentals:{listing['id']}.{suffix}")
    if not payload or not recent_snapshot(fetched, 30):
        return None
    figures = payload["data"]
    source = payload["source"]
    fiscal = figures.get("fiscal")
    metrics = figures.get("metrics", {})
    annual = statement_rows([{
        "period_end": fiscal, "source": source, "updated_at": fetched, "basis": "Provider-reported annual",
        "currency": figures.get("currency"), "revenue": metrics.get("Revenue (annual)"),
        "net_profit": metrics.get("Net profit (annual)"), "roce_pct": metrics.get("ROCE (%)"),
        "total_debt": metrics.get("Debt (annual)") if figures.get("balance_date") == fiscal else None,
        "operating_cash_flow": metrics.get("Operating cash flow (annual)") if figures.get("cashflow_date") == fiscal else None,
    }])
    profile = {"sector": figures.get("sector"), "source": source, "updated_at": fetched}
    return market.data.result({"annual": annual, "profile": profile}, source, fetched, stale=True)


def approved_disclosures(exchange, symbol, identifier, company):
    if not os.getenv("INVESTO_PENNY_EXCHANGE_FILINGS_RIGHTS", "").strip():
        return [], []
    feeds = [market.data.nse_filings(kind) for kind in ("Announcements", "Financial results")] if exchange == "NSE" else [
        market.data.bse_filings(identifier),
    ]
    matched = []
    for feed in feeds:
        for item in feed["data"] or []:
            if exchange == "NSE" and item.get("symbol") != symbol and item.get("company") != market.data.company_key(company):
                continue
            topic = "Results" if item.get("kind") == "Financial results" else next(
                (label for label, pattern in DISCLOSURE_TERMS.items() if re.search(pattern, item["title"], re.I)), None,
            )
            matched.append(dict(item, topic=topic))
    return normalize_events(matched), feeds


def render(config, listing, *, overview_only=False, panel=None):
    with st.spinner("Loading company information…"):
        feed = company_bundle(config, listing["exchange"], listing["id"])
        if not (feed and feed["data"]) and local_preview_enabled():
            feed = saved_company(listing) or feed
    bundle = (feed or {}).get("data") or {}
    if feed and feed["data"]:
        st.caption(f"Company feed {feed['source']} · Updated {date_text(feed['fetched'])}" + (" · Cached fallback" if feed["stale"] else ""))
    if overview_only or panel == "Overview":
        overview(listing, bundle.get("profile", {}))
        if bundle.get("annual"):
            annual = bundle["annual"][0]
            st.caption(f"Fiscal year ended {date_text(annual['period_end'])} · {annual['source']} · "
                       f"Updated {date_text(annual['updated_at'])} · {annual['currency']}")
            st.table([{"Metric": label, "Value": value_text(annual[field])} for field, label in FINANCIALS.items()
                      if annual[field] is not None])
        return
    if not (feed and feed["data"]):
        if config and config[0] == "licensed":
            st.info("The company feed returned no verified detail for this listing.")
        else:
            st.caption("Financial statements and media coverage depend on the available company data feed.")
    panels = ["Overview", "News & filings", "Business growth", "Developments & risks"]
    if panel is None:
        panel = st.radio("Company research", panels, horizontal=True,
                         key=f"penny_research:{listing['exchange']}:{listing['id']}")
    if panel == "Overview":
        overview(listing, bundle.get("profile", {}))
    elif panel == "Business growth":
        business_growth(bundle)
    else:
        filings, sources = approved_disclosures(listing["exchange"], listing["symbol"], listing["id"], listing["name"])
        disclosures = normalize_events([*bundle.get("disclosures", []), *filings])
        for source in sources:
            st.caption(f"{source['source']} · Updated {date_text(source['fetched'])}" + (" · Cached fallback" if source["stale"] else ""))
        if panel == "News & filings":
            news(bundle.get("media", []), disclosures)
        else:
            developments(listing, bundle, disclosures)
        sources_for(listing["exchange"], listing["symbol"], listing["name"])


def overview(listing, profile):
    st.markdown("#### Company overview")
    st.text(text(profile.get("description"), 1200) or "N/A")
    site = website(profile.get("website"))
    if site:
        st.link_button("Company website", site)
    details = {"ISIN": listing.get("isin"), "Sector": text(profile.get("sector")) or listing.get("sector"), "Website": site}
    for field, label in (("products_services", "Products and services"), ("management", "Management"), ("promoters", "Promoters")):
        raw = profile.get(field)
        values = [value for item in raw[:15] if (value := text(item))] if isinstance(raw, list) else []
        details[label] = ", ".join(values) or None
    promoter = market.percent(profile.get("promoter_pct"))
    public = market.percent(profile.get("public_pct"))
    details["Promoter holding (%)"] = listing.get("promoter_pct") if promoter is None else promoter
    details["Public shareholding (%)"] = public
    details["Institutional shareholding (%)"] = market.percent(profile.get("institutional_pct"))
    st.table([{"Field": label, "Value": value_text(value)} for label, value in details.items()])
    st.caption(f"Profile source {value_text(text(profile.get('source')))} · As of {date_text(profile.get('as_of'))} · "
               f"Updated {date_text(profile.get('updated_at'))}")
    ownership_source = text(profile.get("ownership_source")) or listing.get("ownership_source")
    ownership_date = profile.get("ownership_as_of") or listing.get("ownership_as_of")
    st.caption(f"Shareholding source {value_text(ownership_source)} · Period ended {date_text(ownership_date)} · "
               f"Updated {date_text(profile.get('ownership_updated_at') or listing.get('fetched'))}")
    st.link_button("Official shareholding filings", EXCHANGE_LINKS[listing["exchange"]]["Shareholding patterns"])


def show_events(items, *, show_stage=False):
    if not items:
        st.info("N/A")
        return
    for item in items[:15]:
        st.text(item["title"])
        if item["summary"]:
            st.text(item["summary"])
        stage = item["stage"] or ("Status N/A" if show_stage else None)
        metadata = [item["publisher"], date_text(item["published"]), item["topic"], stage]
        st.caption(" · ".join(filter(None, metadata)))
        st.link_button("Open original source", item["url"])


def news(media, disclosures):
    st.markdown("#### Media reports")
    show_events(media)
    st.markdown("#### Company disclosures")
    show_events(disclosures)


def business_growth(bundle):
    st.markdown("#### Business growth")
    frequency = st.radio("Reporting period", ["Quarterly", "Annual"], horizontal=True)
    rows = bundle.get(frequency.lower(), [])
    if not rows:
        st.info("Reported financial statements are unavailable for this listing.")
        st.table([{"Metric": metric, "Value": "N/A"} for metric in
                  (*FINANCIALS.values(), "Revenue YoY", "Profit YoY", "3-year CAGR", "5-year CAGR")])
        return
    groups = list(dict.fromkeys((row["currency"], row["basis"]) for row in rows))
    currency, basis = groups[0] if len(groups) == 1 else st.selectbox(
        "Reporting basis", groups, format_func=lambda pair: f"{pair[0]} · {pair[1]}",
    )
    rows = [row for row in rows if (row["currency"], row["basis"]) == (currency, basis)]
    st.caption(f"{currency}, reported units · {basis}")
    shown = []
    for row in rows:
        prior = comparable_prior(rows, row, 1) or {}
        shown.append({"Period ended": date_text(row["period_end"]),
                      **{label: value_text(row[field]) for field, label in FINANCIALS.items()},
                      "Revenue YoY (%)": value_text(growth(row["revenue"], prior.get("revenue"))),
                      "Profit YoY (%)": value_text(growth(row["net_profit"], prior.get("net_profit"))),
                      "Source": row["source"], "Updated": date_text(row["updated_at"]),
                      "Filing": row["url"]})
    st.dataframe(shown, hide_index=True, width="stretch",
                 column_config={"Filing": st.column_config.LinkColumn(display_text="Open source")})
    annual = bundle.get("annual", [])
    annual = [row for row in annual if (row["currency"], row["basis"]) == (currency, basis)]
    latest = annual[0] if annual else {}
    cagr = []
    for years in (3, 5):
        prior = (comparable_prior(annual, latest, years) or {}) if annual else {}
        cagr.append({"Horizon": f"{years} years", "From": date_text(prior.get("period_end")),
                     "To": date_text(latest.get("period_end")),
                     "Revenue CAGR (%)": value_text(growth(latest.get("revenue"), prior.get("revenue"), years)),
                     "Profit CAGR (%)": value_text(growth(latest.get("net_profit"), prior.get("net_profit"), years))})
    st.table(cagr)
    st.caption("YoY compares matching periods. CAGR needs positive starting and ending values. A move from a loss to profit is labeled Turnaround.")
    series = pd.DataFrame(rows).set_index("period_end").sort_index()
    series.index = pd.to_datetime(series.index)
    for fields, scale in ((["revenue", "net_profit"], currency), (["operating_margin_pct"], "%")):
        chart = series[fields].dropna(axis=1, how="all")
        if not chart.empty:
            st.line_chart(chart.rename(columns=FINANCIALS), y_label=scale)


def developments(listing, bundle, disclosures):
    st.markdown("#### Business developments")
    show_events([item for item in disclosures if item["topic"] in TOPICS[1:6]], show_stage=True)
    st.caption("Development status is shown when the original source supplies it.")
    st.markdown("#### Risks and regulatory disclosures")
    annual = bundle.get("annual", [])
    if annual:
        current = annual[0]
        prior = comparable_prior(annual, current, 1) or {}
        old, new = prior.get("total_debt"), current["total_debt"]
        change = new - old if old is not None and new is not None else None
        st.caption(f"Debt source {current['source']} · Period ended {date_text(current['period_end'])} · "
                   f"Updated {date_text(current['updated_at'])}")
        st.text(f"Annual debt change ({current['currency']})  {value_text(change)}")
        if prior:
            st.caption(f"Comparison period {date_text(prior['period_end'])} · {prior['source']}")
    else:
        st.text("Annual debt change  N/A")
    profile = bundle.get("profile", {})
    pledged = market.percent(profile.get("pledged_pct"))
    holding = profile if pledged is not None else listing
    st.text(f"Promoter holdings pledged (%)  {value_text(pledged if pledged is not None else listing.get('pledged_pct'))}")
    st.caption(f"Pledge source {value_text(holding.get('ownership_source'))} · As of {date_text(holding.get('ownership_as_of'))} · "
               f"Updated {date_text(holding.get('ownership_updated_at') or holding.get('fetched'))}")
    show_events([item for item in disclosures if item["topic"] in TOPICS[6:]])
