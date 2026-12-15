"""Build the recovery screen from completed NSE and BSE cash-market CSV reports."""
import calendar
import csv
import io
import json
import logging
import math
import os
import ssl
import tempfile
import zipfile
from functools import lru_cache
from datetime import timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen

URLS = {
    "NSE": "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{}_F_0000.csv.zip",
    "BSE": "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{}_F_0000.CSV",
}
MAX_BYTES = 12_000_000


def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def parse(raw, exchange, day):
    entries = {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if r["TradDt"] != day.isoformat() or r["Src"] != exchange:
            raise ValueError("Wrong report date or exchange")
        isin = r["ISIN"].strip()
        if not (isin.startswith("INE") and isin[7:9] == "01"):
            continue
        volume = float(r["TtlTradgVol"] or 0)
        close = float(r["ClsPric"] or 0)
        if 0 < close < math.inf and volume > entries.get(isin, (0,))[0]:
            entries[isin] = (volume, close, r["TckrSymb"].strip().upper())
    if len(entries) < 1000:
        raise ValueError("Incomplete equity report")
    return entries


@lru_cache(maxsize=1)
def tls():
    return ssl.create_default_context()


def report(folder, exchange, day):
    stamp = day.strftime("%Y%m%d")
    path = folder / (exchange + stamp + ".csv")
    if path.exists():
        try:
            return parse(path.read_bytes(), exchange, day)
        except (ValueError, KeyError, csv.Error):
            logging.warning("Replacing invalid cached report %s", path.name)
    req = Request(URLS[exchange].format(stamp), headers={
        "User-Agent":"InvestoAI/1.0", "Accept":"*/*",
        "Referer":"https://www." + exchange.lower() + "india.com/"})
    with urlopen(req, timeout=20, context=tls()) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversize report")
    if raw.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = [f for f in archive.infolist() if f.filename.lower().endswith(".csv")]
            if len(files) != 1 or files[0].file_size > MAX_BYTES:
                raise ValueError("Invalid report archive")
            raw = archive.read(files[0])
    records = parse(raw, exchange, day)
    atomic_write(path, raw)
    return records


def month_before(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return day.replace(year=year, month=month+1, day=min(day.day,calendar.monthrange(year,month+1)[1]))


def session_pair(folder, target):
    # Only walk back a missing date when both archives report no file.
    for offset in range(8):
        day = target - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        reports = {}
        for exchange in URLS:
            try:
                reports[exchange] = report(folder, exchange, day)
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
        if len(reports) == 2:
            return day, reports
        if reports:
            raise ValueError("Only one exchange published the session")
    raise ValueError("No common session")


def calculate(folder, target, listings, rank):
    day, current = session_pair(folder, target)
    targets = [month_before(day, n) for n in (12, 6, 1)] + [day-timedelta(days=7),day-timedelta(days=1)]
    history = [session_pair(folder, t) for t in targets]
    eligible = []
    totals = {}
    for exchange, records in current.items():
        symbols = {v[2]:isin for isin,v in records.items()}
        totals[exchange] = len(records)
        before = len(eligible)
        for listing in listings:
            if listing["exchange"] != exchange:
                continue
            isin = symbols.get(listing["symbol"])
            if not isin or not all(isin in pair[exchange] for _,pair in history):
                continue
            price = records[isin][1]
            changes = [100 * (price / pair[exchange][isin][1] - 1) for _,pair in history]
            eligible.append(dict(listing, company_name=listing["name"], price=price,
                                 **dict(zip(("return_1y","return_6m","return_1m","return_1w","return_1d"),changes))))
        if len(eligible) - before < 100:
            raise ValueError("Insufficient exchange coverage")
    result = rank(eligible, day)
    result.update(totals=totals, source="Bhavcopy", anchors=[d.isoformat() for d,_ in history])
    return result


def read(folder):
    try:
        data = json.loads((folder/"recovery.json").read_text(encoding="utf8"))
        if (isinstance(data, dict) and isinstance(data.get("rows"), list)
                and isinstance(data.get("date"),str) and data.get("source") == "Bhavcopy"):
            return data
    except (OSError, ValueError):
        pass
    return None


def refresh(folder, target, listings, rank):
    prior = read(folder)
    if prior and prior["date"] >= target.isoformat():
        return
    reports = folder/"bhavcopy"
    reports.mkdir(parents=True, exist_ok=True)
    result = calculate(reports, target, listings, rank)
    if not prior or result["date"] > prior["date"]:
        atomic_write(folder/"recovery.json", json.dumps(result,allow_nan=False).encode())
    for path in reports.glob("???[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].csv"):
        if path.name[:3] in URLS and path.name[3:11] < (target-timedelta(days=380)).strftime("%Y%m%d"):
            path.unlink(missing_ok=True)
