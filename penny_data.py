"""Data sources and screening rules for low-priced NSE and BSE cash equities."""

import os
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from urllib.parse import urlsplit
from zipfile import is_zipfile

import pandas as pd
import requests
import streamlit as st

import investo_data as data
from market_data import number

EXCHANGES = ("NSE", "BSE")
EXCHANGE_REPORTS = {
    "NSE": data.NSE + "/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip",
    "BSE": "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{day:%Y%m%d}_F_0000.CSV",
}
QUOTE_FIELDS = {
    "price": "Price (₹)", "change_pct": "Daily change (%)", "market_cap": "Market cap (₹)",
    "volume": "Volume (shares)", "traded_value": "Traded value (₹)",
}
FUNDAMENTAL_FIELDS = {
    "pe": "P/E", "roe_pct": "ROE (%)", "roce_pct": "ROCE (%)", "debt_to_equity": "Debt/equity (×)",
    "revenue_growth_pct": "Revenue growth (%)", "profit_growth_pct": "Profit growth (%)",
    "net_profit": "Annual net profit (₹)", "promoter_pct": "Promoter holding (%)",
    "pledged_pct": "Promoter shares pledged (% of promoter holding)",
}
STATUS_FIELDS = {"lower_circuit": "Lower circuit (₹)", "upper_circuit": "Upper circuit (₹)",
                 "suspension": "Suspension status", "surveillance": "Surveillance flags"}
RETURN_PERIODS = ("1d", "1w", "1m", "6m", "1y", "2y")
LOW_LIQUIDITY = 100_000
HIGH_DEBT = 2.0
MAX_AGE = timedelta(days=4)


def provider():
    mode = os.getenv("INVESTO_PENNY_PROVIDER", "").strip().lower()
    if not mode or not os.getenv("INVESTO_PENNY_DISPLAY_RIGHTS", "").strip():
        return None
    if mode == "exchange":
        return mode, "", "Final exchange bhavcopy"
    url = os.getenv("INVESTO_PENNY_FEED_URL", "").strip().rstrip("/")
    parts = urlsplit(url)
    if (mode != "licensed" or parts.scheme != "https" or not parts.hostname
            or parts.username or parts.password or parts.query or parts.fragment):
        raise ValueError("Configure the licensed provider with an HTTPS base URL.")
    return mode, url, os.getenv("INVESTO_PENNY_FEED_NAME", "").strip() or "Licensed market data"


def as_of(value):
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value).isoformat()
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(data.IST).isoformat() if parsed.utcoffset() is not None else None
    except ValueError:
        return None


def stale(asof):
    stamp = as_of(asof)
    return bool(stamp and datetime.now(data.IST).date() - date.fromisoformat(stamp[:10]) >= MAX_AGE)


def percent(value):
    value = number(value)
    return value if value is not None and 0 <= value <= 100 else None


def nonnegative(value):
    value = number(value)
    return value if value is not None and value >= 0 else None


def row_number(value):
    return None if isinstance(value, bool) else number(value)


def normalize_listing(raw, exchange):
    symbol, name = str(raw.get("symbol") or "").strip().upper(), str(raw.get("name") or "").strip()
    identifier = str(raw.get("id") or symbol).strip().upper()
    if raw.get("exchange") != exchange or not name or len(name) > 200:
        return None
    if not all(re.fullmatch(r"[A-Z0-9&._-]{1,35}", value) for value in (symbol, identifier)):
        return None
    if exchange == "BSE" and not re.fullmatch(r"[0-9]{6}", identifier):
        return None
    if exchange == "NSE" and identifier != symbol:
        return None
    isin = str(raw.get("isin") or "").strip().upper()
    row = dict(exchange=exchange, symbol=symbol, name=name, id=identifier,
               isin=isin if re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", isin) else None)
    for field in QUOTE_FIELDS.keys() | FUNDAMENTAL_FIELDS.keys() | {"lower_circuit", "upper_circuit"}:
        row[field] = row_number(raw.get(field))
    for field in ("price", "market_cap", "volume", "traded_value", "lower_circuit", "upper_circuit"):
        row[field] = nonnegative(row[field])
    for field in ("promoter_pct", "pledged_pct"):
        row[field] = percent(row[field])
    for field in ("as_of", "fundamentals_as_of", "ownership_as_of", "status_as_of"):
        row[field] = as_of(raw.get(field))
    if not row["as_of"] or date.fromisoformat(row["as_of"][:10]) > datetime.now(data.IST).date():
        return None
    row["session"] = as_of(raw.get("session") or row["as_of"])
    if not row["session"] or row["session"][:10] > row["as_of"][:10]:
        return None
    row["session"] = row["session"][:10]
    prior = row_number(raw.get("previous_close"))
    row["daily_change"] = row_number(raw.get("daily_change"))
    if prior is not None and prior > 0 and row["price"] is not None and row["price"] > 0:
        row["daily_change"] = row["price"] - prior
        row["change_pct"] = 100 * row["daily_change"] / prior
    row["market_status"] = raw.get("market_status") if raw.get("market_status") in (
        "Pre-open", "Open", "Closed", "Halted", "Final report",
    ) else None
    sector = raw.get("sector")
    row["sector"] = (sector.strip()[:100] or None) if isinstance(sector, str) else None
    row["adjusted_price"] = row_number(raw.get("adjusted_price"))
    row["adjusted_52w_high"] = row_number(raw.get("adjusted_52w_high"))
    row["adjustment"] = raw.get("adjustment") if raw.get("adjustment") in ("splits", "total_return") else None
    series = raw.get("recent_adjusted_closes")
    row["recent_adjusted_closes"] = {}
    if isinstance(series, dict) and row["adjustment"]:
        for day, value in series.items():
            stamp, close = as_of(day), row_number(value)
            if stamp and stamp[:10] <= row["session"] and close is not None and close > 0:
                row["recent_adjusted_closes"][stamp[:10]] = close
        row["recent_adjusted_closes"] = dict(sorted(row["recent_adjusted_closes"].items())[-30:])
    anchors = raw.get("adjusted_return_anchors")
    row["adjusted_return_anchors"] = {}
    if isinstance(anchors, dict) and row["adjustment"]:
        for period in RETURN_PERIODS:
            point = anchors.get(period)
            if not isinstance(point, dict):
                continue
            day, close = as_of(point.get("date")), row_number(point.get("close"))
            if day and day[:10] < row["session"] and close is not None and close > 0:
                row["adjusted_return_anchors"][period] = {"date": day[:10], "close": close}
    row["recent_volume"] = {}
    volumes = raw.get("recent_volume")
    if isinstance(volumes, dict):
        for day, value in volumes.items():
            stamp, shares = as_of(day), row_number(value)
            if stamp and stamp[:10] in row["recent_adjusted_closes"] and shares is not None and shares >= 0:
                row["recent_volume"][stamp[:10]] = shares
    for field in ("fundamentals_source", "ownership_source", "status_source", "surveillance"):
        value = raw.get(field)
        row[field] = value.strip()[:200] or None if isinstance(value, str) else None
    suspended = raw.get("suspended")
    row["reported_suspended"] = suspended is True
    row["suspension"] = ("Suspended" if suspended else "Not suspended") if isinstance(suspended, bool) else None
    if not row["status_as_of"] or not row["status_source"]:
        row.update(dict.fromkeys(STATUS_FIELDS))
    row["demo"] = raw.get("demo") is True
    row["delayed"] = raw.get("delayed") is not False
    row["provider_stale"] = raw.get("stale") is True
    return row


def parse_bhavcopy(content, exchange, day, directory):
    plain = BytesIO(content)
    compression = "zip" if is_zipfile(plain) else None
    plain.seek(0)
    frame = pd.read_csv(plain, compression=compression, dtype=str, keep_default_na=False)
    required = {"TradDt", "ISIN", "TckrSymb", "ClsPric", "PrvsClsgPric", "TtlTradgVol", "TtlTrfVal"}
    if not required <= set(frame.columns):
        raise ValueError("Missing exchange report fields")
    valid = frame["TradDt"].eq(day.isoformat()) & frame["ISIN"].str.fullmatch(r"INE[A-Z0-9]{4}01[A-Z0-9]{3}")
    if exchange == "NSE":
        valid &= frame["SctySrs"].isin(["EQ", "BE", "BZ", "SM", "ST"])
    listings = []
    for item in frame.loc[valid].itertuples(index=False):
        code = getattr(item, "FinInstrmId", "")
        symbol = item.TckrSymb.strip()
        identifier = (code or symbol) if exchange == "BSE" else symbol
        listing = directory.get(identifier) or directory.get(symbol)
        name = listing["name"] if listing else getattr(item, "FinInstrmNm", "")
        close, prior = number(item.ClsPric), number(item.PrvsClsgPric)
        listings.append(dict(exchange=exchange, id=identifier, symbol=symbol or identifier, name=name, isin=item.ISIN,
                             series=getattr(item, "SctySrs", ""), open=number(getattr(item, "OpnPric", None)),
                             high=number(getattr(item, "HghPric", None)), low=number(getattr(item, "LwPric", None)),
                             price=close, previous_close=prior, volume=item.TtlTradgVol, traded_value=item.TtlTrfVal,
                             as_of=day.isoformat(), market_status="Final report"))
    if not listings:
        raise ValueError("No cash equities in exchange report")
    return listings


@st.cache_data(ttl=3600, max_entries=2, show_spinner=False)
def exchange_directory(exchange):
    loaders = (lambda: data.nse_directory("Mainboard"), lambda: data.nse_directory("SME")) if exchange == "NSE" else (
        data.bse_directory,)
    directory = {}
    for load in loaders:
        try:
            for item in load():
                if item["code"]:
                    directory[item["code"]] = item
                directory[item["symbol"]] = item
        except Exception:
            continue
    return directory


def exchange_listings(exchange):
    def report(day):
        url = EXCHANGE_REPORTS[exchange].format(day=day)
        response = data.get(url)
        return parse_bhavcopy(response.content, exchange, day, exchange_directory(exchange))

    return data.latest_report(report)


def licensed_json(url, resource, params):
    token = os.getenv("INVESTO_PENNY_FEED_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.get(f"{url}/{resource}", params=params, headers=headers,
                            timeout=(4, 12), allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Data provider returned HTTP {response.status_code}")
    return response.json()


def licensed_listings(url, exchange):
    payload = licensed_json(url, "listings", {"exchange": exchange})
    if payload.get("exchange") != exchange or not isinstance(payload.get("rows"), list):
        raise ValueError("Invalid exchange listings response")
    flags = {flag: payload[flag] for flag in ("demo", "delayed", "stale", "session", "market_status") if flag in payload}
    return [{**row, **flags} for row in payload["rows"] if isinstance(row, dict)]


@st.cache_data(ttl=900, max_entries=8, show_spinner=False)
def listings(config, exchange):
    mode, url, name = config
    source = f"{exchange} {name}" if mode == "exchange" else name
    cache_id = sha256(repr(config).encode()).hexdigest()[:24]

    def load():
        raw = exchange_listings(exchange) if mode == "exchange" else licensed_listings(url, exchange)
        rows = {}
        for item in raw:
            row = normalize_listing(item, exchange)
            if row:
                rows.setdefault(row["id"], row)
        if raw and not rows:
            raise ValueError("No valid listings for the requested exchange")
        return list(rows.values())

    return data.last_good(f"penny:listings:{cache_id}:{exchange}", [(source, load)], 3)


@st.cache_data(ttl=3600, max_entries=200, show_spinner=False)
def adjusted_history(config, exchange, identifier):
    mode, url, source = config
    if mode == "exchange" and not os.getenv("INVESTO_PENNY_YAHOO_APPROVED", "").strip():
        return None
    cache_id = sha256(repr(config).encode()).hexdigest()[:24]

    def load():
        if mode == "exchange":
            symbol = f"{identifier}.{'NS' if exchange == 'NSE' else 'BO'}"
            history = data.yf.Ticker(symbol, session=data.yahoo_session()).history(
                period="1y", interval="1d", auto_adjust=False, raise_errors=True, timeout=8,
            )
            adjusted = history["Adj Close"].dropna()
            closes = {index.date().isoformat(): float(close) for index, close in adjusted.items()
                      if number(close) is not None and close > 0}
            if not closes:
                raise ValueError("No adjusted history")
            return {"closes": closes, "adjustment": "total_return", "as_of": max(closes), "delayed": True,
                    "demo": False, "stale": False}
        raw = licensed_json(url, "history", {"exchange": exchange, "id": identifier, "period": "1y"})
        if (raw.get("exchange") != exchange or raw.get("id") != identifier
                or not isinstance(raw.get("rows"), list)
                or raw.get("adjustment") not in ("splits", "total_return")):
            raise ValueError("No corporate-action-adjusted history")
        closes = {}
        for row in raw["rows"]:
            if not isinstance(row, dict):
                continue
            day = as_of(row.get("date"))
            close = row_number(row.get("adjusted_close"))
            if day and close is not None and close > 0 and date.fromisoformat(day[:10]) <= datetime.now(data.IST).date():
                closes[day[:10]] = close
        return {"closes": closes, "adjustment": raw["adjustment"], "demo": raw.get("demo") is True,
                "as_of": as_of(raw.get("as_of")), "delayed": raw.get("delayed") is not False,
                "stale": raw.get("stale") is True}

    source = data.YAHOO if mode == "exchange" else source
    return data.last_good(f"penny:history:{cache_id}:{exchange}:{identifier}", [(source, load)], 3)


def risk_flags(row):
    flags = []
    if row["traded_value"] is not None and row["traded_value"] < LOW_LIQUIDITY:
        flags.append("Low liquidity")
    if row["net_profit"] is not None and row["net_profit"] < 0:
        flags.append("Annual loss")
    if row["debt_to_equity"] is not None and row["debt_to_equity"] >= HIGH_DEBT:
        flags.append("High debt")
    if row["pledged_pct"] is not None and row["pledged_pct"] > 0:
        flags.append("Promoter pledge")
    return flags


def screen(rows, settings):
    def within(value, lower, upper=None):
        return (not lower and not upper) or (value is not None and value >= lower and (not upper or value <= upper))

    matched = [row for row in rows if (
        row["price"] is not None and 0 < row["price"] < settings["maximum"]
        and row["price"] >= settings["minimum"]
        and within(row["market_cap"], settings["min_cap"], settings["max_cap"])
        and within(row["traded_value"], settings["min_turnover"])
        and (not settings["max_debt"] or row["debt_to_equity"] is not None
             and 0 <= row["debt_to_equity"] <= settings["max_debt"])
        and (not settings["profitable"] or row["net_profit"] is not None and row["net_profit"] > 0)
    )]
    field = settings["sort"]
    known = sorted((r for r in matched if r[field] is not None), key=lambda r: r[field], reverse=settings["descending"])
    return known + [r for r in matched if r[field] is None]
