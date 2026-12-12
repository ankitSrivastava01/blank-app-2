"""Daily SQLite snapshots for media headlines and official market news."""

import json
import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from threading import Event, Lock, Thread
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

import streamlit as st

from company_announcements import NSE_FEED, company_name_key, sec_filing_rows
from company_growth import sec_get
from investo_data import IST
from investo_news import NEWS_AGE, recent_news
from market_data import yahoo_session
from news_store import active_companies, read_snapshot, save_snapshot


LOG = logging.getLogger(__name__)
LOCKS = tuple(Lock() for _ in range(16))
MARKETS = {
    "IN": ('("Indian stocks" OR Nifty OR Sensex) when:7d', (
        ("Reserve Bank of India", "https://rbi.org.in/pressreleases_rss.xml", "rbi.org.in"),
    )),
    "US": ('("U.S. stocks" OR "Wall Street" OR "S&P 500") when:7d', (
        ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", "federalreserve.gov"),
        ("SEC press releases", "https://www.sec.gov/news/pressreleases.rss", "sec.gov"),
    )),
}


def refresh_channel(key, fetch: Callable, combine=None):
    key = f"news:feed:{key}"
    with LOCKS[hash(key) % len(LOCKS)]:
        saved = read_snapshot(key)
        now = datetime.now(timezone.utc)
        attempted = datetime.fromisoformat(saved["attempted"]) if saved.get("attempted") else None
        updated = datetime.fromisoformat(saved["updated"]) if saved.get("updated") else None
        today = now.astimezone(IST).date()
        if attempted and attempted.astimezone(IST).date() == today and (
            (updated and updated.astimezone(IST).date() == today) or now - attempted < timedelta(hours=1)
        ):
            return saved
        saved["attempted"] = now.isoformat()
        try:
            items = fetch()
            saved["items"] = combine(items, saved.get("items") or []) if combine else items
            saved["updated"] = now.isoformat()
        except Exception as exc:
            LOG.info("News channel %s failed (%s)", key, type(exc).__name__)
        save_snapshot(key, saved)
        return saved


def rss_date(value, default_tz):
    try:
        result = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        try:
            result = datetime.fromisoformat(value)
        except ValueError:
            result = datetime.strptime(value, "%d-%b-%Y %H:%M:%S")
    return (result if result.tzinfo else result.replace(tzinfo=default_tz)).astimezone(timezone.utc)


def rss_items(url, domain, publisher, *, query=None, timezone_hint=timezone.utc):
    headers = {"User-Agent": "InvestoAI/1.0 (public-company financial research)"} if domain == "sec.gov" else {}
    response = yahoo_session().get(url, params=query, headers=headers, timeout=8)
    response.raise_for_status()
    raw = response.content
    if len(raw) > 5_000_000 or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("Unexpected RSS content")
    root = ElementTree.fromstring(raw)
    if root.tag.rsplit("}", 1)[-1].lower() not in {"rss", "rdf", "feed"}:
        raise ValueError("Expected an RSS or Atom feed")
    rows = []
    for item in root.findall(".//{*}item") + root.findall(".//{*}entry"):
        link = item.find("{*}link")
        url = (link.get("href") or link.text or "").strip() if link is not None else ""
        target = urlsplit(url)
        host = target.hostname or ""
        if target.scheme not in {"http", "https"} or not (host == domain or host.endswith("." + domain)):
            continue
        url = urlunsplit(("https", target.netloc, target.path, target.query, ""))
        title = " ".join(item.findtext("{*}title", "").split())[:500]
        source = publisher or item.findtext("{*}source", "Google News").strip()
        if publisher == "NSE announcement":
            description = item.findtext("{*}description", "")
            subject = re.search(r"\bSUBJECT\s*:\s*([^|<]+)", description, re.I)
            if subject:
                title = f"{title}: {' '.join(subject[1].split()[:20])}"
        stamp = next((value for name in ("pubDate", "published", "updated", "date")
                      if (value := item.findtext(f"{{*}}{name}", "").strip())), "")
        try:
            published = rss_date(stamp, timezone_hint)
        except (TypeError, ValueError, OverflowError):
            continue
        if title:
            rows.append((title, source, published, url))
    return rows


def google_news(query, region):
    return rss_items("https://news.google.com/rss/search", "news.google.com", None,
                     query={"q": query, "hl": f"en-{region}", "gl": region, "ceid": f"{region}:en"})


def headline_rows(saved):
    return [(title, publisher, datetime.fromisoformat(published), url)
            for title, publisher, published, url in saved.get("items", [])]


def stored_headlines(key, fetch):
    def merge(current, previous):
        rows = recent_news(current + headline_rows({"items": previous}))
        return [[title, publisher, date.isoformat(), url] for title, publisher, date, url in rows]
    return refresh_channel(key, fetch, merge)


def market_news(region):
    query, sources = MARKETS[region]
    feeds = {"Media headlines": stored_headlines(f"{region}:market:media", lambda: google_news(query, region))}
    for publisher, url, domain in sources:
        feeds[publisher] = stored_headlines(f"{region}:market:{domain}", lambda: rss_items(url, domain, publisher))
    return feeds


def saved_market_headlines(region):
    _, sources = MARKETS[region]
    rows = []
    for source in ("media", *(domain for _, _, domain in sources)):
        rows.extend(channel_rows(read_snapshot(f"news:feed:{region}:market:{source}")) or [])
    return recent_news(rows)


def merger_news(region):
    geography = "(India OR NSE OR BSE)" if region == "IN" else '("United States" OR Nasdaq OR NYSE)'
    query = f'{geography} (merger OR acquisition OR takeover OR "buyout deal") when:{NEWS_AGE.days}d'
    feeds = {"Media reports": stored_headlines(f"{region}:mergers:media", lambda: google_news(query, region))}
    if region == "IN":
        feeds["NSE company disclosures"] = nse_announcement_feed()
    else:
        publisher, url, domain = MARKETS["US"][1][-1]
        feeds["SEC regulatory releases"] = stored_headlines(f"US:market:{domain}",
                                                            lambda: rss_items(url, domain, publisher))
    return feeds


def company_key(company):
    identity = [company["region"], company["exchange"], company["symbol"], company.get("cik")]
    return sha256(json.dumps(identity).encode()).hexdigest()[:24]


def company_media(company):
    name = company["name"].replace('"', "")
    label = company_name_key(name)
    symbol = re.compile(rf"(?<!\w){re.escape(company['symbol'])}(?!\w)")
    region = company["region"]
    short_name = re.sub(r"\s+(?:limited|ltd\.?|inc\.?|corp\.?)$", "", name, flags=re.I)
    query = f'("{short_name}" OR "{company["symbol"]}") ({company["exchange"]} OR stock OR shares) when:{NEWS_AGE.days}d'
    def fetch():
        return [row for row in google_news(query, region)
                if (label and f" {label} " in f" {company_name_key(row[0].removesuffix(' - ' + row[1]))} ")
                or (len(company["symbol"]) >= 3 and symbol.search(row[0].removesuffix(" - " + row[1])))]
    return stored_headlines(f"company:{company_key(company)}:media", fetch)


def nse_announcement_feed():
    return stored_headlines("IN:nse:announcements",
                            lambda: rss_items(NSE_FEED, "nseindia.com", "NSE announcement", timezone_hint=IST))


def nse_announcements(company):
    label = company_name_key(company["name"])
    saved = nse_announcement_feed()
    return [row for row in recent_news(headline_rows(saved)) if label and company_name_key(row[0].partition(": ")[0]) == label]


def channel_rows(feed):
    return recent_news(headline_rows(feed)) if feed.get("updated") else None


def show_refresh_time(feed):
    if not feed.get("updated"):
        st.caption("A successful refresh is unavailable for this source.")
        return
    updated = datetime.fromisoformat(feed["updated"]).astimezone(IST)
    saved = " · Using saved items" if feed["attempted"] != feed["updated"] else ""
    st.caption(f"Last successful refresh {updated:%d %b %Y, %H:%M} IST{saved}")


def company_filings(cik):
    def fetch():
        payload = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        return sec_filing_rows(payload, cik, limit=8)
    return refresh_channel(f"US:sec:{cik}", fetch)


def track_company(company):
    key = f"news:company:{company_key(company)}"
    saved = read_snapshot(key)
    today = datetime.now(IST).date().isoformat()
    if saved.get("day") != today:
        save_snapshot(key, {"day": today, "company": company})


def refresh_daily_news():
    for region in MARKETS:
        market_news(region)
        merger_news(region)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    for company in active_companies(cutoff):
        company_media(company)
        if company.get("cik"):
            company_filings(company["cik"])
        elif company["exchange"] == "NSE":
            nse_announcements(company)


@st.cache_resource(show_spinner=False)
def start_daily_news():
    stop = Event()

    def run():
        while not stop.is_set():
            try:
                refresh_daily_news()
            except Exception:
                LOG.exception("Daily news refresh failed.")
            stop.wait(900)

    Thread(target=run, name="investo-daily-news", daemon=True).start()
    return stop
