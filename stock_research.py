"""Retrieve dated market evidence and build structured company reports."""

import json
import re
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import streamlit as st

import investo_data as data
from financial_model import Evidence, ResearchInput, StockReport
from investo_analysis import technicals
from market_data import number
from model_inference import generate

REGULATOR_FEEDS = {
    "RBI": ("rbi.org.in", "https://www.rbi.org.in/pressreleases_rss.xml"),
    "SEBI": ("sebi.gov.in", "https://www.sebi.gov.in/sebirss.xml"),
}


def linked_evidence(identifier, row, stale=False):
    url = row.get("url") or ""
    return Evidence(id=identifier, source=row["publisher"], url=url if url.startswith("https://") else None,
                    timestamp=row.get("published"), text=row["title"][:320], stale=stale)


def company_headlines(stock):
    feed = data.headlines(stock["name"])
    if feed["data"] is None:
        return feed
    company = data.company_key(stock["name"])
    symbol = re.compile(rf"(?<![A-Za-z0-9]){re.escape(stock['symbol'])}(?![A-Za-z0-9])")
    rows = []
    for row in feed["data"]:
        title = row["title"].removesuffix(f" - {row['publisher']}")
        if (company and f" {company} " in f" {data.company_key(title)} ") or symbol.search(title):
            rows.append(row)
    return dict(feed, data=rows)


@st.cache_data(ttl=1800, show_spinner=False)
def regulator_headlines(publisher):
    host, url = REGULATOR_FEEDS[publisher]

    def load():
        raw = data.get(url).content
        if len(raw) > 2_000_000 or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
            raise ValueError("Invalid regulator feed")
        rows = []
        for item in ElementTree.fromstring(raw).findall(".//item"):
            link = item.findtext("link", "").strip()
            title = item.findtext("title", "").strip()
            parts = urlsplit(link)
            domain = parts.hostname or ""
            if title and parts.scheme == "https" and (domain == host or domain.endswith("." + host)):
                rows.append(dict(title=f"Market-wide context; relevance to company unverified. {title}",
                                 publisher=publisher, url=link, published=data.timestamp(item.findtext("pubDate"))))
        if not rows:
            raise ValueError("No supported regulator feed entries")
        return rows[:2]

    return data.last_good(f"research:regulator:{publisher}", [(publisher, load)], 7)


def research_input(stock):
    ticker, alias = stock["ticker"], stock["alias"]
    chart = data.history(ticker, alias)
    finance = data.fundamentals(ticker, alias)
    close, change, day = data.latest_quote(chart)
    fundamentals = finance["data"]
    quote_url = f"https://finance.yahoo.com/quote/{quote(alias or ticker, safe='')}/"
    evidence = [Evidence(id="listing", source=stock["exchange"], text=f"{stock['name']} · {stock['symbol']}")]
    if close is not None:
        series = technicals(data.history_frame(chart["data"]))
        recent = series.iloc[-1]
        metrics = {key: round(value, 2) for key in ("Volume", "RSI 14", "MACD", "SMA 50", "EMA 20")
                   if (value := number(recent[key])) is not None}
        evidence.append(Evidence(id="price", source=chart["source"], url=quote_url, timestamp=day,
                                 stale=not data.quote_usable(chart, day), text=json.dumps({
                                     "closing_price_inr": round(close, 2),
                                     "daily_change_percent": round(change, 2) if change is not None else None, **metrics},
                                     separators=(",", ":"))))
    if fundamentals:
        compact = dict(fundamentals, metrics={key: round(value, 2) for key, value in fundamentals["metrics"].items()
                                             if value is not None})
        evidence.append(Evidence(id="financials", source=finance["source"], url=quote_url,
                                 timestamp=fundamentals.get("fiscal"), stale=finance["stale"],
                                 text=json.dumps(compact, ensure_ascii=False, separators=(",", ":"))))
    headlines = company_headlines(stock)
    latest_news = sorted(headlines["data"] or [], key=lambda row: row.get("published") or "", reverse=True)
    for index, row in enumerate(latest_news[:3]):
        evidence.append(linked_evidence(f"news{index}", row, headlines["stale"]))
    if stock["exchange"] == "NSE":
        filings = data.nse_filings("Announcements")
        key = data.company_key(stock["name"])
        rows = [row for row in filings["data"] or [] if row["symbol"] == stock["symbol"] or row["company"] == key]
    else:
        filings = data.bse_filings(stock["code"])
        rows = filings["data"] or []
    for index, row in enumerate(rows[:2]):
        evidence.append(linked_evidence(f"filing{index}", row, filings["stale"]))
    for regulator in REGULATOR_FEEDS:
        feed = regulator_headlines(regulator)
        for index, row in enumerate((feed["data"] or [])[:1]):
            evidence.append(linked_evidence(f"{regulator.lower()}{index}", row, feed["stale"]))
    if len(evidence) == 1:
        raise ValueError("Company evidence is unavailable.")
    return ResearchInput(company=stock["name"], ticker=ticker, data_timestamp=day, evidence=evidence)


def research_stock(stock):
    request = research_input(stock)
    try:
        report = generate("research", request, StockReport)
    except Exception:
        report = None
    return report, request.evidence
