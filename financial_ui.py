"""Streamlit views for background financial research and sentiment inference."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

import streamlit as st

from financial_model import ResearchInput
from model_inference import model_name
from news_processor import process_news
from sentiment_analyzer import headline_baseline
from stock_research import linked_evidence, research_stock

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="financial-inference")
_capacity = BoundedSemaphore(6)


def submit(key, target, *args):
    if not _capacity.acquire(blocking=False):
        st.info("The research engine is busy. Try again shortly.")
        return
    try:
        future = _pool.submit(target, *args)
    except Exception:
        _capacity.release()
        raise
    future.add_done_callback(lambda _: _capacity.release())
    st.session_state[key] = future


def show_sources(answer, evidence):
    for item in evidence:
        if answer is not None and item.id not in answer.sources:
            continue
        status = " · cached fallback" if item.stale else ""
        label = f"{item.id} · {item.source} · {item.timestamp or 'Date unavailable'}{status}"
        if item.url:
            st.link_button(label, item.url)
        else:
            st.caption(label)


@st.fragment(run_every=2)
def research_panel(stock):
    key = "financial-report:" + stock["ticker"]
    job = st.session_state.get(key)
    st.caption(f"Model: {model_name()} · Uses company financials, filings, headlines and market context.")
    if st.button("Generate AI guidance", disabled=bool(job and not job.done()), key=key + ":run"):
        submit(key, research_stock, stock)
        job = st.session_state.get(key)
    if job is None:
        return
    if not job.done():
        st.status("Retrieving evidence and preparing the report", expanded=False)
        return
    try:
        answer, evidence = job.result()
    except Exception:
        st.info("Company evidence could not be retrieved.")
        return
    if answer is None:
        st.info("A validated model report is unavailable. The retrieved sources are listed below.")
        show_sources(None, evidence)
        show_evidence(evidence)
        return
    for label, value in answer.model_dump(exclude={"company", "ticker", "sources", "data_timestamp"}).items():
        if value:
            st.markdown(f"**{label.replace('_', ' ').capitalize()}**")
            for line in value if isinstance(value, list) else [value]:
                st.text(line)
    st.caption(f"Latest price date {answer.data_timestamp or 'unavailable'}")
    show_sources(answer, evidence)
    show_evidence(evidence)
    export = {"report": answer.model_dump(),
              "cited_evidence": [item.model_dump() for item in evidence if item.id in answer.sources]}
    st.download_button("Download report JSON", json.dumps(export, indent=2, ensure_ascii=False), file_name="stock-research.json",
                       mime="application/json")


def show_evidence(evidence):
    with st.expander("Retrieved figures and excerpts"):
        for item in evidence:
            st.caption(f"{item.id} · {item.source} · {item.timestamp or 'Date unavailable'}")
            st.text(item.text)


@st.fragment(run_every=2)
def news_analysis_panel(stock, feed):
    rows = (feed["data"] or [])[:12]
    if not rows:
        return
    ticker = stock["ticker"]
    titles = st.selectbox("Analyze a company headline", range(len(rows)), index=None,
                          format_func=lambda index: rows[index]["title"], key=f"nlp-headline:{ticker}")
    if titles is None:
        return
    row = rows[titles]
    request = ResearchInput(company=stock["name"], ticker=ticker, headline_only=True,
                            data_timestamp=row["published"], evidence=[linked_evidence("headline", row, feed["stale"])])
    key = f"nlp-result:{ticker}:{row['url']}"
    job = st.session_state.get(key)
    if st.button("Analyze headline", disabled=bool(job and not job.done()), key=key + ":run"):
        submit(key, process_news, request)
        job = st.session_state.get(key)
    if not job:
        return
    if not job.done():
        st.status("Analyzing this headline", expanded=False)
        return
    try:
        answer = job.result()
        st.caption("Model analysis · headline only")
    except Exception:
        answer = headline_baseline(request)
        st.caption("Keyword fallback · model unavailable · headline only")
    st.markdown(f"**{answer.news_sentiment.capitalize()} tone** · {answer.news_category.replace('_', ' ')}")
    st.text(answer.summary)
    st.caption("The effect on the business or its stock price is uncertain from a headline alone.")
    show_sources(answer, request.evidence)
    with st.expander("Analysis JSON"):
        st.json(answer.model_dump())
