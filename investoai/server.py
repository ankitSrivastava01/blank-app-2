"""InvestoAI's public boundary. Serves derived screens and private accounts."""

import csv
import gzip
import json
import tempfile
import logging
import math
import os
import re
import sqlite3
import threading
import time
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from wsgiref.simple_server import make_server

import accounts
import bhavcopy
import news_ai
import pages
import prices


PUBLIC = Path(__file__).parent / "public"
ASSETS = {"/visits.js": ("visits.js", "text/javascript"),
          "/library.css": ("library.css", "text/css"),
          "/calculator.mjs": ("calculator.mjs", "text/javascript"),
          "/consent.js": ("consent.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"),
          "/app.mjs": ("app.mjs", "text/javascript")}
IST = timezone(timedelta(hours=5, minutes=30))
EXCHANGES = ("NSE", "BSE")
ENDPOINT = ("https://bharatstockapi.com/v1/screener?exchange={exchange}&page={page}&page_size=200"
            "&sort_by=market_cap&sort_order=desc")
GROWTH = ("revenue_growth_yoy", "profit_growth_yoy")
RETURNS = ("return_1y", "return_6m", "return_1m", "return_1w", "return_1d")
LIMITS = (10, 25, 50, 100, 500, 1000, 2000)
BANDS = ("Under ₹10", "₹10 to <₹25", "₹25 to <₹50", "₹50 to <₹100", "₹100 to <₹500", "₹500 to <₹1,000",
         "₹1,000 to <₹2,000", "₹2,000 and above")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request_json(url):
    key = os.getenv("BHARATSTOCK_API_KEY", "").strip()
    if not key:
        raise ValueError("Missing server configuration")
    request = Request(url, headers={"X-API-Key": key, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        return json.load(response)


def fetch():
    rows = []
    for exchange in EXCHANGES:
        page = pages = 1
        symbols = set()
        while page <= pages:
            if rows:
                time.sleep(1.2)
            payload = request_json(ENDPOINT.format(exchange=exchange, page=page))
            meta, batch = payload["pagination"], payload["data"]
            if page == 1:
                total, pages, size = meta["total_items"], meta["total_pages"], meta["page_size"]
                if total < 1 or not 1 <= size <= 200 or pages != math.ceil(total / size):
                    raise ValueError("Invalid pagination")
            if (meta["page"] != page or meta["total_items"] != total or meta["total_pages"] != pages
                    or meta["page_size"] != size or len(batch) != min(size, total - len(symbols))):
                raise ValueError("Incomplete exchange page")
            for row in batch:
                if row["exchange"] != exchange or not row["symbol"] or row["symbol"] in symbols:
                    raise ValueError("Duplicate or misplaced listing")
                symbols.add(row["symbol"])
            rows.extend(batch)
            page += 1
        if len(symbols) != total:
            raise ValueError("Incomplete exchange")
        logging.info("Downloaded %s listings from %s", total, exchange)
    return rows


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def percentile(values, value):
    lower = bisect_left(values, value)
    tied = bisect_right(values, value) - lower
    return (lower + (tied - 1) / 2) / (len(values) - 1)


def recovery_screen(rows, session):
    matches = []
    compared = 0
    for row in rows:
        if not numeric(row.get("price")) or row["price"] <= 0:
            continue
        if not all(numeric(row.get(k)) for k in RETURNS):
            continue
        compared += 1
        year, half, month, week, day = (row[k] for k in RETURNS)
        if year < 0 and half < 0 and month > 0 and week > 0 and day > 0:
            matches.append(row)
    matches.sort(key=lambda r: (-r["return_1m"], -r["return_1d"], r["exchange"], r["symbol"]))
    return dict(date=session.isoformat(), compared=compared, rows=[
        dict(exchange=r["exchange"], symbol=r["symbol"], name=str(r.get("company_name") or r["symbol"])[:120],
             sector=str(r.get("sector") or "Sector unavailable")[:80],
             industry=str(r.get("industry") or "").strip()[:80],
             category=sum(r["price"] >= limit for limit in LIMITS))
        for r in matches])


def add_daily_returns(rows, session, prior_date, closes):
    expected = session - timedelta(days=3 if session.weekday() == 0 else 1)
    if prior_date != expected:
        return
    for row in rows:
        previous = closes.get((row["exchange"], row["symbol"]))
        if (row.get("last_trade_date") == session.isoformat() and not numeric(row.get("return_1d"))
                and numeric(previous) and previous > 0 and numeric(row.get("price"))):
            row["return_1d"] = 100 * (row["price"] / previous - 1)


@lru_cache(maxsize=1)
def directory():
    with PUBLIC.with_name("directory.csv").open(encoding="utf-8", newline="") as stream:
        entries = list(csv.DictReader(stream))
    listings = [dict(exchange=r["exchange"], symbol=r["symbol"], name=r["name"],
                     sector=r["sector"] or "Sector unavailable") for r in entries]
    return dict(date=min(r["downloaded"] for r in entries), rows=listings,
                totals=dict(Counter(r["exchange"] for r in listings)))


def derive(rows, now):
    cutoff = now.date() - timedelta(days=int(now.hour < 17))
    sessions = {}
    for row in rows:
        if row.get("exchange") not in EXCHANGES or row.get("price_stale") is not False:
            continue
        try:
            day = date.fromisoformat(row.get("last_trade_date"))
        except (TypeError, ValueError):
            continue
        if day > cutoff or (now.date() - day).days > 7:
            continue
        symbol = row.get("symbol")
        if isinstance(symbol, str) and re.fullmatch(r"[A-Za-z0-9&._+ -]{1,64}", symbol):
            sessions.setdefault(day, {})[(row["exchange"], symbol)] = row
    if not sessions:
        raise ValueError("No recent session")
    session = max(sessions)
    if len(sessions[session]) < max(10, sum(map(len, sessions.values())) * 0.75):
        raise ValueError("Incomplete ranking universe")
    cohort = [r for r in sessions[session].values()
              if numeric(r.get("price")) and r["price"] > 0
              and all(numeric(r.get(k)) for k in GROWTH)]
    if len(cohort) < 2:
        raise ValueError("Missing financial comparisons")
    comparisons = [sorted(r[k] for r in cohort) for k in GROWTH]
    ranked = []
    for row in cohort:
        if any(row[k] <= 0 for k in GROWTH):
            continue
        revenue, profit = [percentile(values, row[k]) for values, k in zip(comparisons, GROWTH)]
        # Explicit allowlist. Never serialize the provider response or a slice of its keys.
        ranked.append({
            "exchange": row["exchange"],
            "symbol": row["symbol"],
            "name": str(row.get("company_name") or row["symbol"])[:120],
            "sector": str(row.get("sector") or "Sector unavailable")[:80],
            "industry": str(row.get("industry") or "").strip()[:80],
            "category": sum(row["price"] >= limit for limit in LIMITS),
            "score": round(50 * (revenue + profit)),
            "revenue": round(100 * revenue),
            "profit": round(100 * profit),
        })
    ranked.sort(key=lambda r: (-r["score"], r["symbol"], r["exchange"]))
    return {"date": session.isoformat(), "rows": ranked, "categories": BANDS, "compared": len(cohort),
            "recovery": recovery_screen(sessions[session].values(), session)}


def examples():
    companies = [
        ("CEDAR", "Cedar Motors", "Automotive"), ("ORBIT", "Orbit Circuits", "Electronics"),
        ("RIVAA", "Rivaa Textiles", "Textiles"), ("TERRA", "Terra Materials", "Materials"),
        ("TIDAL", "Tidal Logistics", "Logistics"), ("NORTH", "Northline Foods", "Consumer goods"),
        ("SAGE", "Sage Pharma", "Healthcare"), ("FLINT", "Flint Industries", "Manufacturing"),
        ("HALO", "Halo Energy", "Energy"), ("BLOOM", "Bloom Retail", "Retail"),
        ("ARROW", "Arrow Banking", "Banking"), ("GROVE", "Grove Finance", "Finance"),
        ("DUNE", "Dune Systems", "Technology"), ("KINET", "Kinet Mobility", "Automotive"),
        ("WILLOW", "Willow Homes", "Real estate"), ("VALE", "Vale Power", "Energy"),
        ("PINE", "Pine Systems", "Technology"), ("LINEN", "Linen Works", "Textiles"),
        ("LOOM", "Loom Fabrics", "Textiles"), ("VOLT", "Volt Motors", "Automotive"),
        ("FERN", "Fern Pharma", "Healthcare"), ("WEFT", "Weft Mills", "Textiles"),
        ("SPARK", "Spark Power", "Energy"), ("WAVE", "Wave Circuits", "Electronics"),
    ]
    return [dict(symbol=s, company_name=n, sector=sector, industry=sector, exchange="NSE", price_stale=False,
                 last_trade_date="2026-01-02", price=(36,75,320,810,1340,2410)[i%6]+i/2 if i<18 else (5,6,8,12,17,23)[i-18],
                 return_1y=-i, return_6m=-3, return_1m=i, return_1w=2, return_1d=i%3-1,
                 revenue_growth_yoy=[27,19,11,24,8,21,15,14,25,9,29,6,11,7,15,5,3,10,16,22,7,18,23,13][i],
                 profit_growth_yoy=[21,25,11,28,18,26,9,14,24,16,19,12,13,5,6,7,2,10,17,22,8,15,20,12][i])
            for i, (s,n,sector) in enumerate(companies)]


FIELDS = ("last_trade_date", "exchange", "symbol", "company_name", "sector", "industry",
          "price", "price_stale", *GROWTH, *RETURNS, "nse_count", "bse_count")
ROOT = PUBLIC.parent.parent
FALLBACK = PUBLIC.parent / "rankings.csv"
lock = threading.Lock()
worker = None
news_worker = None
update_status = ""
recovery_status = ""


def storage():
    default = ROOT / ("data" if os.getenv("RENDER") == "true" else ".cache")
    return Path(os.getenv("INVESTO_CSV_DIR") or default) / "investoai"


def target_date(now):
    day = now.date() - timedelta(days=(now.hour, now.minute) < (18, 30))
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def read_csv(path, now):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("Empty screen")
    for row in rows:
        row["price_stale"] = row["price_stale"].lower() != "false"
        for field in ("price", *GROWTH, *RETURNS):
            row[field] = float(row[field]) if row.get(field) else None
    # Reproduce the original session even during a prolonged outage.
    day = max(date.fromisoformat(r["last_trade_date"]) for r in rows if not r["price_stale"])
    if day > now.date() - timedelta(days=now.hour < 17):
        raise ValueError("Future screen")
    screen = derive(rows, now.replace(year=day.year, month=day.month, day=day.day, hour=19))
    if rows[0].get("bse_count"):
        screen["totals"] = {ex: int(rows[0][ex.lower()+"_count"]) for ex in EXCHANGES}
        screen["recovery"]["totals"] = screen["totals"]
    screen["previous"] = day < target_date(now)
    return screen


def saved_screen(path, now):
    try:
        return read_csv(path, now)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, AttributeError, csv.Error) as exc:
        logging.warning("Cannot read saved rankings (%s)", type(exc).__name__)
        return None


def bundled_recovery():
    with FALLBACK.with_name("recovery.csv").open(encoding="utf-8", newline="") as stream:
        entries = list(csv.DictReader(stream))
    return dict(date=entries[0]["date"], compared=int(entries[0]["compared"]),
                source="Saved Bhavcopy", totals={ex:int(entries[0][ex]) for ex in EXCHANGES},
                rows=[dict(exchange=r["exchange"],symbol=r["symbol"], name=r["name"], sector=r["sector"],
                           industry=r["industry"], category=int(r["category"])) for r in entries])


def bundled_screen(now):
    try:
        with FALLBACK.open(encoding="utf-8", newline="") as stream:
            entries = list(csv.DictReader(stream))
        day = date.fromisoformat(entries[0]["date"])
        compared = int(entries[0]["compared"])
        if day > now.date() or compared < len(entries):
            return None
        rows = []
        for entry in entries:
            if entry["date"] != day.isoformat() or int(entry["compared"]) != compared:
                return None
            row = {k: entry[k] for k in ("symbol", "name", "sector", "industry")}
            row["category"] = int(entry["category"])
            if row["category"] not in range(len(BANDS)):
                return None
            for key in ("revenue", "profit", "score"):
                row[key] = int(entry[key])
                if not 0 <= row[key] <= 100:
                    return None
            rows.append(row)
        return dict(date=day.isoformat(), compared=compared, rows=rows, categories=BANDS,
                    previous=day < target_date(now), limited=False)
    except (OSError, IndexError, KeyError, ValueError, TypeError, csv.Error):
        return None


def refresh_csv(folder, now):
    path = folder / "screen.csv"
    target = target_date(now)
    previous = saved_screen(path, now)
    if previous and previous.get("totals") and previous["date"] >= target.isoformat():
        return
    folder.mkdir(parents=True, exist_ok=True)
    # Exclusive creation coordinates requests, process restarts and workers.
    # Permit one recovery attempt after the provider's UTC quota reset.
    recovery = now.date() > target and (now.hour, now.minute) >= (5, 35)
    marker = folder / (target.isoformat() + (".dualretry" if recovery else ".dual"))
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return
    rows = fetch()
    totals = Counter(r["exchange"] for r in rows)
    result = derive(rows, now)
    if previous and (result["date"] < previous["date"] or
                     (previous.get("totals") and result["date"] == previous["date"])):
        return
    session = [dict(r, nse_count=totals["NSE"], bse_count=totals["BSE"]) for r in rows
               if r.get("last_trade_date") == result["date"] and r.get("price_stale") is False
               and r.get("exchange") in EXCHANGES]
    available = Counter(r["exchange"] for r in session if numeric(r.get("price")) and r["price"] > 0)
    if any(available[ex] < max(1, totals[ex] * 0.25) for ex in EXCHANGES):
        raise ValueError("Missing exchange session")
    if previous:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            closes = {(r["exchange"],r["symbol"]): float(r["price"]) for r in csv.DictReader(stream)
                      if r["last_trade_date"] == previous["date"] and r["exchange"] in EXCHANGES
                      and r["price_stale"].lower() == "false" and r["price"]}
        add_daily_returns(session, date.fromisoformat(result["date"]),
                          date.fromisoformat(previous["date"]), closes)
    fd, filename = tempfile.mkstemp(dir=folder)
    temp = Path(filename)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(session)
        if read_csv(temp, now)["rows"] != result["rows"]:
            raise ValueError("CSV validation failed")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    for old in folder.glob("????-??-??.*"):
        if old.suffix in (".attempt", ".retry", ".dual", ".dualretry") and old.stem < target.isoformat():
            old.unlink(missing_ok=True)


def refresh_safely(folder):
    global update_status
    try:
        refresh_csv(folder, datetime.now(IST))
    except Exception as exc:
        if isinstance(exc, HTTPError) and exc.code == 429:
            update_status = "BharatStock rate limit reached."
        elif isinstance(exc, HTTPError) and exc.code in (401, 402, 403):
            update_status = "BharatStock access needs attention."
        else:
            update_status = "The full exchange download could not be verified."
        logging.warning("Keeping saved rankings (%s)", exc.code if isinstance(exc, HTTPError)
                        else type(exc).__name__)


def daily_updates(folder):
    global recovery_status
    next_attempt = 0
    last_target = None
    while True:
        target = target_date(datetime.now(IST))
        if target != last_target or time.monotonic() >= next_attempt:
            try:
                bhavcopy.refresh(folder, target, directory()["rows"], recovery_screen)
                recovery_status = ""
            except Exception as exc:
                recovery_status = "Waiting for verified NSE and BSE reports."
                logging.warning("Recovery refresh failed for %s (%s)", target,
                                exc.code if isinstance(exc, HTTPError) else type(exc).__name__)
            next_attempt = time.monotonic() + 3600
            last_target = target
        if os.getenv("BHARATSTOCK_API_KEY", "").strip():
            refresh_safely(folder)
        time.sleep(300)


def market_snapshot():
    global worker
    render = os.getenv("RENDER") == "true"
    folder = storage()
    path = folder / "screen.csv"
    default = "bharatstock" if render or path.exists() else "demo"
    source = os.getenv("PRICE_SOURCE", default).strip().lower()
    if source == "demo" and not render:
        return dict(derive(examples(), datetime(2026, 1, 2, 18, tzinfo=IST)), demo=True, date=None,
                    directory=directory())
    if source not in ("bharatstock", "csv"):
        return None
    if source == "bharatstock":
        with lock:
            if worker is None or not worker.is_alive():
                worker = threading.Thread(target=daily_updates, args=(folder,), daemon=True)
                worker.start()
    now = datetime.now(IST)
    saved = saved_screen(path, now)
    if not saved or saved["previous"]:
        fallback = bundled_screen(now)
        if fallback and (not saved or fallback["date"] > saved["date"]):
            saved = fallback
    if saved:
        try:
            recovery = bundled_recovery()
            existing = saved.get("recovery") or {}
            if recovery["date"] <= target_date(now).isoformat() and (
                    not existing.get("compared") or recovery["date"] > existing["date"]):
                saved = dict(saved, recovery=recovery)
        except (OSError, ValueError, IndexError, KeyError, csv.Error):
            logging.warning("Saved recovery screen unavailable")
    if saved:
        saved = dict(saved, directory=directory())
        daily = bhavcopy.read(folder)
        current = saved.get("recovery") or {}
        if daily and current.get("date","") <= daily["date"] <= target_date(now).isoformat():
            saved["recovery"] = daily
        if saved.get("recovery"):
            saved["recovery"] = dict(saved["recovery"],
                                     previous=saved["recovery"]["date"] < target_date(now).isoformat(),
                                     update_status=recovery_status)
    if saved and update_status and (saved["previous"] or not saved.get("totals")):
        return dict(saved, update_status=update_status)
    return saved


def snapshot():
    global news_worker
    screen = market_snapshot()
    if not screen:
        return None
    folder = storage()
    listings = screen["directory"]["rows"]
    if os.getenv("PRICE_SOURCE","").lower() != "csv" and os.getenv("NEWS_ENABLED","true").lower()=="true":
        with lock:
            if news_worker is None or not news_worker.is_alive():
                news_worker = threading.Thread(target=news_ai.run, args=(folder,listings),daemon=True)
                news_worker.start()
    try:
        screen["news"] = news_ai.rankings(folder,listings,int(time.time()))
    except (OSError, news_ai.sqlite3.Error):
        logging.warning("Cannot read the news database")
        screen["news"] = {"rows":[]}
    if prices_enabled():
        screen = dict(screen, price_view=True)
    return screen


def prices_enabled():
    return os.getenv("INVESTO_PRICE_DISPLAY", "").lower() == "true"


def price_history(request):
    if not prices_enabled() or not isinstance(request, dict):
        return {"error": "Price display is disabled on this server."}
    try:
        points = prices.history(storage(), request.get("exchange"), request.get("symbol"),
                                target_date(datetime.now(IST)))
        return {"points": points}
    except (OSError, sqlite3.Error):
        return {"error": "Could not read closing prices. Please try again."}


def app(environ, start_response):
    path = environ["PATH_INFO"]
    if path == "/api/account":
        return accounts.api(storage(), environ, start_response)
    status, mime = "200 OK", "text/plain"
    headers = []
    if path == "/api/history" and environ["REQUEST_METHOD"] == "POST":
        mime = "application/json"
        try:
            size = int(environ.get("CONTENT_LENGTH") or 0)
            if not 0 < size <= 1024 or not environ.get("HTTP_X_INVESTO") == "1":
                raise ValueError
            result = price_history(json.loads(environ["wsgi.input"].read(size)))
            payload = json.dumps(result, allow_nan=False).encode()
        except (ValueError, RecursionError):
            status, payload = "400 Bad Request", b"{}"
    elif environ["REQUEST_METHOD"] not in ("GET", "HEAD"):
        status, payload = "405 Method Not Allowed", b"Unsupported method"
    elif resource := pages.resource(path):
        mime, content, policy = resource
        payload = content.encode()
        if policy:
            headers.append(("Content-Security-Policy", policy))
    elif path in ASSETS:
        filename, mime = ASSETS[path]
        payload = (PUBLIC / filename).read_bytes()
    elif path in ("/health", "/_stcore/health"):
        payload = b"ok"
    elif path == "/api/screen":
        result = snapshot()
        if not result:
            status = "503 Service Unavailable"
        mime = "application/json"
        payload = json.dumps(result or {"error": "Rankings are pending."}, allow_nan=False).encode()
    else:
        status, payload = "404 Not Found", b"Not found"
    if mime == "application/json":
        headers.append(("Vary", "Accept-Encoding"))
        if "gzip" in [item.strip() for item in environ.get("HTTP_ACCEPT_ENCODING", "").lower().split(",")]:
            payload = gzip.compress(payload, compresslevel=3)
            headers.append(("Content-Encoding", "gzip"))
    start_response(status, headers + [("Content-Type", mime + "; charset=utf-8"), ("Content-Length", str(len(payload))),
                            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer")])
    if environ["REQUEST_METHOD"] == "HEAD":
        return [b""]
    return [payload[i:i+16384] for i in range(0,len(payload),16384)]


if __name__ == "__main__":
    if os.getenv("RENDER") != "true":
        os.environ.setdefault("INVESTO_PRICE_DISPLAY", "true")
    with make_server("127.0.0.1", int(os.getenv("PORT", "8510")), app) as httpd:
        httpd.serve_forever()
