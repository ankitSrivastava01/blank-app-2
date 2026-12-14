"""InvestoAI's public boundary. The only dynamic response contains derived screens."""

import json
import logging
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
from wsgiref.simple_server import make_server


PUBLIC = Path(__file__).parent / "public"
ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.mjs": ("app.mjs", "text/javascript")}
IST = timezone(timedelta(hours=5, minutes=30))
ENDPOINT = ("https://bharatstockapi.com/v1/screener?exchange=NSE&page=1&page_size=200"
            "&sort_by=market_cap&sort_order=desc")
GROWTH = ("revenue_growth_yoy", "profit_growth_yoy")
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


industries = {}


def load_industries(symbols):
    for symbol in symbols:
        try:
            info = request_json("https://bharatstockapi.com/v1/stocks/" + quote(symbol, safe="") + "?exchange=NSE")
            if info.get("symbol") == symbol and info.get("exchange") == "NSE":
                with lock:
                    industries[symbol] = str(info.get("industry") or "").strip()[:80]
        except HTTPError as exc:
            if exc.code != 404:
                logging.warning("Industry lookup paused (%s)", exc.code)
                return
        except (OSError, ValueError, AttributeError):
            logging.warning("Industry lookup paused")
            return
        time.sleep(1)


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def percentile(values, value):
    lower = sum(v < value for v in values)
    tied = values.count(value)
    return (lower + (tied - 1) / 2) / (len(values) - 1)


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
    return {"date": session.isoformat(), "rows": ranked, "categories": BANDS, "compared": len(cohort)}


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
                 revenue_growth_yoy=[27,19,11,24,8,21,15,14,25,9,29,6,11,7,15,5,3,10,16,22,7,18,23,13][i],
                 profit_growth_yoy=[21,25,11,28,18,26,9,14,24,16,19,12,13,5,6,7,2,10,17,22,8,15,20,12][i])
            for i, (s,n,sector) in enumerate(companies)]


lock = threading.Lock()
cached = None
expires = 0


def snapshot():
    global cached, expires
    default = "bharatstock" if os.getenv("RENDER") == "true" else "demo"
    source = os.getenv("PRICE_SOURCE", default).strip().lower()
    if source == "demo" and os.getenv("RENDER") != "true":
        return dict(derive(examples(), datetime(2026, 1, 2, 18, tzinfo=IST)), demo=True, date=None)
    if source != "bharatstock":
        return None
    with lock:
        if time.monotonic() >= expires:
            try:
                rows, expanded = fetch()
                cached = derive(rows, datetime.now(IST))
                cached["limited"] = not expanded
                missing = [r["symbol"] for r in cached["rows"]
                           if not r["industry"] and r["symbol"] not in industries]
                if missing:
                    threading.Thread(target=load_industries, args=(missing,), daemon=True).start()
                expires = time.monotonic() + 1800
            except Exception as exc:
                logging.warning("BharatStock screen unavailable (%s)", exc.code if isinstance(exc, HTTPError)
                                else type(exc).__name__)
                cached = None
                expires = time.monotonic() + 300
        if cached:
            return dict(cached, rows=[dict(r, industry=r["industry"] or industries.get(r["symbol"], ""))
                                      for r in cached["rows"]])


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
