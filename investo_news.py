"""Recent company news and a summary based on published headlines."""

import re
from datetime import datetime, timedelta, timezone

import streamlit as st


NEWS_AGE = timedelta(days=7)
TOPICS = {
    "earnings and financial results": r"\b(?:earnings|results|revenue|net profit|quarterly profit)\b",
    "contracts and orders": r"\b(?:contracts?|order wins?|wins? (?:an? )?orders?)\b",
    "mergers and acquisitions": r"\b(?:mergers?|acquisitions?|acquires?|takeovers?)\b",
    "dividends and buybacks": r"\b(?:dividends?|buybacks?|buy.backs?)\b",
    "regulatory developments": r"\b(?:sebi|regulatory|regulators?|penalty|penalties)\b",
    "share price moves": r"\b(?:share prices?|stock prices?|shares (?:rise|fall|jump|drop|gain|slide))\b",
}


def recent_news(rows, *, now=None):
    now = now or datetime.now(timezone.utc)
    dated = (row for row in rows if row[2] and now - NEWS_AGE <= row[2] <= now)
    seen_titles, seen_urls = set(), set()
    recent = []
    for title, publisher, published, url in sorted(dated, key=lambda row: row[2], reverse=True):
        title = title.removesuffix(f" - {publisher}").strip()
        key = " ".join(re.findall(r"\w+", title.casefold()))
        if not key or key in seen_titles or url in seen_urls:
            continue
        seen_titles.add(key)
        seen_urls.add(url)
        recent.append((title, publisher, published, url))
    return recent


def show_news_brief(rows):
    st.markdown("#### News summary")
    if not rows:
        st.info("No matching company news from the past seven days.")
        return
    topics = [topic for topic, pattern in TOPICS.items() if any(re.search(pattern, row[0], re.I) for row in rows)]
    if topics:
        st.write("Recent coverage includes " + ", ".join(topics) + ".")
    st.caption("Latest items from the past seven days")
    for title, publisher, _, _ in rows[:3]:
        st.text(f"{title} · {publisher}")
