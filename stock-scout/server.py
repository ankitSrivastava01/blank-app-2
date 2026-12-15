"""InvestoAI's public boundary. The only dynamic response contains derived screens."""

import csv
import json
import tempfile
import logging
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from wsgiref.simple_server import make_server


PUBLIC = Path(__file__).parent / "public"
ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.mjs": ("app.mjs", "text/javascript")}
IST = timezone(timedelta(hours=5, minutes=30))
ENDPOINT = ("https://bharatstockapi.com/v1/screener?exchange=NSE&page=1&page_size=200"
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
    rows = request_json(ENDPOINT)["data"]
    seen = {r["symbol"] for r in rows}
    try:
        extra = request_json(ENDPOINT + "&filter=price.lt.50")["data"]
        if not extra or any(numeric(r.get("price")) and r["price"] >= 50 for r in extra):
            raise ValueError("Unsupported price filter")
        rows = rows + [r for r in extra if r["symbol"] not in seen and numeric(r.get("price"))
                       and 0 < r["price"] < 50 and r.get("price_stale") is False]
        return rows, True
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logging.warning("Limited penny coverage (%s)", type(exc).__name__)
        return rows, False


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def percentile(values, value):
    lower = sum(v < value for v in values)
    tied = values.count(value)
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
    matches.sort(key=lambda r: (-r["return_1m"], -r["return_1d"], r["symbol"]))
    return dict(date=session.isoformat(), compared=compared, rows=[
        dict(symbol=r["symbol"], name=str(r.get("company_name") or r["symbol"])[:120],
             sector=str(r.get("sector") or "Sector unavailable")[:80],
             industry=str(r.get("industry") or "").strip()[:80],
             category=sum(r["price"] >= limit for limit in LIMITS))
        for r in matches])


def add_daily_returns(rows, session, prior_date, closes):
    expected = session - timedelta(days=3 if session.weekday() == 0 else 1)
    if prior_date != expected:
        return
    for row in rows:
        previous = closes.get(row["symbol"])
        if (row.get("last_trade_date") == session.isoformat() and not numeric(row.get("return_1d"))
                and numeric(previous) and previous > 0 and numeric(row.get("price"))):
            row["return_1d"] = 100 * (row["price"] / previous - 1)


def derive(rows, now):
    cutoff = now.date() - timedelta(days=int(now.hour < 17))
    sessions = {}
    for row in rows:
        if row.get("exchange") != "NSE" or row.get("price_stale") is not False:
            continue
        try:
            day = date.fromisoformat(row.get("last_trade_date"))
        except (TypeError, ValueError):
            continue
        if day > cutoff or (now.date() - day).days > 7:
            continue
        symbol = row.get("symbol")
        if isinstance(symbol, str) and re.fullmatch(r"[A-Z0-9&._-]{1,35}", symbol):
            sessions.setdefault(day, {})[symbol] = row
    if not sessions:
        raise ValueError("No recent session")
    session = max(sessions)
    if len(sessions[session]) < max(10, len(rows) * 0.75):
        raise ValueError("Incomplete ranking universe")
    cohort = [r for r in sessions[session].values()
              if numeric(r.get("price")) and r["price"] > 0
              and all(numeric(r.get(k)) for k in GROWTH)]
    if len(cohort) < 2:
        raise ValueError("Missing financial comparisons")
    comparisons = [[r[k] for r in cohort] for k in GROWTH]
    ranked = []
    for row in cohort:
        if any(row[k] <= 0 for k in GROWTH):
            continue
        revenue, profit = [percentile(values, row[k]) for values, k in zip(comparisons, GROWTH)]
        # Explicit allowlist. Never serialize the provider response or a slice of its keys.
        ranked.append({
            "symbol": row["symbol"],
            "name": str(row.get("company_name") or row["symbol"])[:120],
            "sector": str(row.get("sector") or "Sector unavailable")[:80],
            "industry": str(row.get("industry") or "").strip()[:80],
            "category": sum(row["price"] >= limit for limit in LIMITS),
            "score": round(50 * (revenue + profit)),
            "revenue": round(100 * revenue),
            "profit": round(100 * profit),
        })
    ranked.sort(key=lambda r: (-r["score"], r["symbol"]))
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
          "price", "price_stale", *GROWTH, *RETURNS, "limited")
ROOT = PUBLIC.parent.parent
FALLBACK = PUBLIC.parent / "rankings.csv"
lock = threading.Lock()
worker = None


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
    screen["limited"] = rows[0].get("limited") == "True"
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
                rows=[dict(symbol=r["symbol"], name=r["name"], sector=r["sector"],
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
    if previous and previous["date"] >= target.isoformat():
        return
    folder.mkdir(parents=True, exist_ok=True)
    # Exclusive creation coordinates requests, process restarts and workers.
    # Permit one recovery attempt after the provider's UTC quota reset.
    recovery = now.date() > target and (now.hour, now.minute) >= (5, 35)
    marker = folder / (target.isoformat() + (".retry" if recovery else ".attempt"))
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return
    rows, expanded = fetch()
    result = derive(rows, now)
    if previous and (not expanded or result["date"] <= previous["date"]):
        return
    session = [dict(r, limited=not expanded) for r in rows
               if r.get("last_trade_date") == result["date"] and r.get("price_stale") is False
               and r.get("exchange") == "NSE"]
    if previous:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            closes = {r["symbol"]: float(r["price"]) for r in csv.DictReader(stream)
                      if r["last_trade_date"] == previous["date"] and r["exchange"] == "NSE"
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
        if old.suffix in (".attempt", ".retry") and old.stem < target.isoformat():
            old.unlink(missing_ok=True)


def refresh_safely(folder):
    try:
        refresh_csv(folder, datetime.now(IST))
    except Exception as exc:
        logging.warning("Keeping saved rankings (%s)", exc.code if isinstance(exc, HTTPError)
                        else type(exc).__name__)


def daily_updates(folder):
    while True:
        refresh_safely(folder)
        time.sleep(300)


def snapshot():
    global worker
    render = os.getenv("RENDER") == "true"
    folder = storage()
    path = folder / "screen.csv"
    default = "bharatstock" if render else ("csv" if path.exists() else "demo")
    source = os.getenv("PRICE_SOURCE", default).strip().lower()
    if source == "demo" and not render:
        return dict(derive(examples(), datetime(2026, 1, 2, 18, tzinfo=IST)), demo=True, date=None)
    if source not in ("bharatstock", "csv"):
        return None
    if source == "bharatstock" and os.getenv("BHARATSTOCK_API_KEY", "").strip():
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
    if saved and not saved.get("recovery", {}).get("compared"):
        try:
            recovery = bundled_recovery()
            if recovery["date"] <= saved["date"]:
                saved = dict(saved, recovery=recovery)
        except (OSError, ValueError, IndexError, KeyError, csv.Error):
            logging.warning("Saved recovery screen unavailable")
    return saved


def app(environ, start_response):
    path = environ["PATH_INFO"]
    status, mime = "200 OK", "text/plain"
    if environ["REQUEST_METHOD"] not in ("GET", "HEAD"):
        status, payload = "405 Method Not Allowed", b"Unsupported method"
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
    start_response(status, [("Content-Type", mime + "; charset=utf-8"), ("Content-Length", str(len(payload))),
                            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer")])
    return [b"" if environ["REQUEST_METHOD"] == "HEAD" else payload]


if __name__ == "__main__":
    with make_server("127.0.0.1", int(os.getenv("PORT", "8510")), app) as httpd:
        httpd.serve_forever()
