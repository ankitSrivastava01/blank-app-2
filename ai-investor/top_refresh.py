"""Refresh the India and US Top Stocks snapshots while the dashboard runs."""

import logging
import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

import investo_data
import investo_store
import penny_data
import nse_daily
import yahoo_prices
from market_data import yahoo_session
from market_research import SERIES, SNAPSHOT_KEY, save_market_research
from penny_company import local_preview_enabled
from stock_signals import (expected_close_session, precompute_screens, read_saved_screen, saved_screens,
                           scan_key, verified_recovery_report, MODES)
from us_market_growth import LICENSED_KEY, RESEARCH_KEY, build_us_report, latest_complete_day, save_us_report


LOG = logging.getLogger(__name__)
STATUS_URL = "https://api.tejhq.dev/v1/status"
DATASET = "https://huggingface.co/datasets/tejhq/indian-markets"
REVISION_URL = "https://huggingface.co/api/datasets/tejhq/indian-markets"
RETRY_DELAY = timedelta(minutes=15)
US_RESEARCH_FILES = "https://dataset.aethereal.top/files"
US_RESEARCH_PAGE = "https://dataset.aethereal.top/datasets/sp500-stock-prices"


def monitor_closes(stop):
    # The dashboard queues the first check immediately. Subsequent checks share
    # its in-flight jobs and persisted retry limits, even without a browser.
    while not stop.wait(60):
        for request in (request_top_refresh, request_us_top_refresh):
            try:
                request()
            except Exception:
                LOG.exception("Background check failed for %s", request.__name__)


@st.cache_resource(show_spinner=False)
def start_close_monitor():
    stop = Event()
    Thread(target=monitor_closes, args=(stop,), name="investo-daily-closes", daemon=True).start()
    return stop


def get_json(url):
    response = yahoo_session().get(url, timeout=8)
    response.raise_for_status()
    return response.json()


def download_prices(revision, filename, folder):
    url = f"{DATASET}/resolve/{revision}/prices_adjusted/{filename}"
    download_file(url, folder / filename)


def download_file(url, path, headers=None):
    with closing(yahoo_session().get(url, timeout=(5, 45), stream=True, headers=headers)) as response:
        if response.status_code == 304:
            return None
        response.raise_for_status()
        with path.open("wb") as destination:
            size = 0
            for chunk in response.iter_content(chunk_size=128 * 1024):
                size += len(chunk)
                if size > 100_000_000:
                    raise ValueError("Unexpected market history file size")
                destination.write(chunk)
        return {request_header: response.headers[response_header]
                for request_header, response_header in (("If-None-Match", "ETag"),
                                                        ("If-Modified-Since", "Last-Modified"))
                if response.headers.get(response_header)}


def refresh_local_prices(expected, previous):
    status = get_json(STATUS_URL)
    available = date.fromisoformat(status["trading_date"])
    if status.get("stage") != "derived" or available > expected or (previous and available <= previous):
        return
    revision = get_json(REVISION_URL)["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Unexpected market history revision")
    first_year = (pd.Timestamp(available) - pd.DateOffset(years=1, days=7)).year
    with TemporaryDirectory(prefix="investo-india-prices-") as temporary:
        folder = Path(temporary)
        for year in range(first_year, available.year + 1):
            for exchange in SERIES:
                download_prices(revision, f"{exchange.lower()}_{year}.parquet", folder)
        save_market_research(folder, available)


def refresh_licensed_prices(config, expected):
    for exchange in penny_data.EXCHANGES:
        feed = penny_data.listings(config, exchange)
        if not feed["stale"] and any(row["session"] == expected.isoformat() and row["adjustment"]
                                    and row["market_status"] in ("Closed", "Final report")
                                    and not row["provider_stale"] and not row["demo"] and not row["reported_suspended"]
                                    for row in feed["data"] or []):
            precompute_screens(investo_data.nifty_members() or {"data": []}, config)
            return


def run_refresh(config, expected):
    try:
        if config:
            refresh_licensed_prices(config, expected)
        elif yahoo_prices.enabled():
            yahoo_prices.refresh(expected)
            if local_preview_enabled():
                report, _ = read_saved_screen(yahoo_prices.SNAPSHOT)
                if not report:
                    local, _ = read_saved_screen(SNAPSHOT_KEY)
                    saved = date.fromisoformat(local["session"]) if local else None
                    if not saved or saved < expected:
                        refresh_local_prices(expected, saved)
    except Exception as exc:
        LOG.warning("India Top Stocks refresh failed (%s).", type(exc).__name__)


@st.cache_resource(show_spinner=False)
def refresh_worker():
    return ThreadPoolExecutor(max_workers=2, thread_name_prefix="market-top-refresh"), Lock(), {}


def queue_refresh(scope, expected, saved_session, task, *args):
    previous = date.fromisoformat(saved_session) if saved_session else None
    if previous and previous >= expected:
        return None
    pool, lock, jobs = refresh_worker()
    with lock:
        pending = jobs.get(scope)
        if pending and not pending.done():
            return pending
        cache_key = f"top-open-refresh:{scope}"
        attempt, fetched = investo_store.snapshot(cache_key)
        now = datetime.now(timezone.utc)
        if attempt and attempt.get("session") == expected.isoformat() and fetched:
            if now - datetime.fromisoformat(fetched) < RETRY_DELAY:
                return None
        investo_store.snapshot(cache_key, {"session": expected.isoformat()})
        jobs[scope] = pool.submit(task, *args)
        return jobs[scope]


def request_top_refresh():
    try:
        expected = date.fromisoformat(expected_close_session(datetime.now(investo_data.IST)))
        daily_job = None
        if nse_daily.background_import_enabled():
            try:
                daily_job = queue_refresh("nse:bhavcopy", expected, nse_daily.latest_session(), nse_daily.refresh, expected)
            except nse_daily.PriceStoreError:
                LOG.warning("Skipping NSE import until the price database is available.")
        config = penny_data.provider()
        config = config if config and config[0] == "licensed" else None
        if config:
            payload = saved_screens(config) or {}
            report = verified_recovery_report(payload.get("screens", {}).get(MODES[1]))
            saved_session = report and report["expected_session"]
            scope = scan_key(config)
        elif yahoo_prices.enabled():
            report, _ = read_saved_screen(yahoo_prices.SNAPSHOT)
            saved_session = report and report["session"]
            scope = yahoo_prices.SNAPSHOT
        else:
            return daily_job
        return queue_refresh(scope, expected, saved_session, run_refresh, config, expected) or daily_job
    except (OSError, ValueError, sqlite3.Error) as exc:
        LOG.info("Could not start India Top Stocks refresh (%s).", type(exc).__name__)
        return None


def us_price_feed():
    url = os.getenv("INVESTO_US_PRICES_URL", "").strip()
    if url and os.getenv("INVESTO_US_DISPLAY_RIGHTS", "").strip():
        return {"licensed": True, "prices_url": url, "profiles_url": os.getenv("INVESTO_US_PROFILES_URL", "").strip(),
                "source": os.getenv("INVESTO_US_FEED_NAME", "Licensed US feed"),
                "universe": os.getenv("INVESTO_US_UNIVERSE", "Listings covered by the configured feed"),
                "basis": os.getenv("INVESTO_US_PRICE_BASIS", "total-return")}
    if local_preview_enabled():
        return {"licensed": False, "prices_url": f"{US_RESEARCH_FILES}/sp500-stock-prices.parquet",
                "profiles_url": f"{US_RESEARCH_FILES}/sp500-companies.csv", "source": "Aethereal Data",
                "universe": "Current S&P 500 constituents", "basis": "total-return"}
    return None


def us_research_version():
    response = yahoo_session().get(US_RESEARCH_PAGE, timeout=8)
    response.raise_for_status()
    match = re.search(r'"dateModified"\s*:\s*"([^"]+)"', response.text)
    return match[1] if match else None


def refresh_us_prices(scope, feed):
    try:
        prices_url, profiles_url = feed["prices_url"], feed["profiles_url"]
        for url in filter(None, (prices_url, profiles_url)):
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
                raise ValueError("US feed URLs must use HTTPS without embedded credentials.")
        if feed["basis"] not in ("split", "total-return"):
            raise ValueError("Unknown US price adjustment basis.")
        cache_key = f"top-feed-validators:{scope}"
        feed_id = sha256(prices_url.encode()).hexdigest()
        previous, _ = investo_store.snapshot(scope)
        has_history = bool(previous and previous.get("history"))
        cached, _ = investo_store.snapshot(cache_key) if has_history else (None, None)
        cached = cached if cached and cached.get("feed_id") == feed_id else {}
        version = None if feed["licensed"] else us_research_version()
        if version and version == cached.get("version"):
            return
        with TemporaryDirectory(prefix="investo-us-prices-") as temporary:
            prices = Path(temporary) / "prices.parquet"
            profiles = Path(temporary) / "profiles.csv" if profiles_url else None
            validators = download_file(prices_url, prices, cached.get("headers"))
            if validators is None:
                return
            if profiles:
                download_file(profiles_url, profiles)
            report = build_us_report(
                [prices], profiles, basis=feed["basis"], source=feed["source"],
                universe=feed["universe"], licensed=feed["licensed"],
            )
        previous, _ = investo_store.snapshot(scope)
        if not report["covered"]:
            return
        if previous and previous["source"] == report["source"] and previous["universe"] == report["universe"]:
            if report["covered"] < previous["covered"] * 0.9:
                return
        if not previous or report["session"] > previous["session"] or (
            report["session"] == previous["session"] and not previous.get("history")
        ):
            save_us_report(report)
        investo_store.snapshot(cache_key, {"feed_id": feed_id, "headers": validators, "version": version})
    except Exception as exc:
        LOG.warning("US Top Stocks refresh failed (%s).", type(exc).__name__)


def request_us_top_refresh():
    try:
        feed = us_price_feed()
        if not feed:
            return None
        scope = LICENSED_KEY if feed["licensed"] else RESEARCH_KEY
        report, _ = read_saved_screen(scope)
        return queue_refresh(scope, latest_complete_day().date(), report["session"] if report and report.get("history") else None,
                             refresh_us_prices, scope, feed)
    except (OSError, ValueError, sqlite3.Error) as exc:
        LOG.info("Could not start US Top Stocks refresh (%s).", type(exc).__name__)
        return None
