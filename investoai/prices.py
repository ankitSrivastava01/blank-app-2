"""Index validated, local Bhavcopy reports without exposing their raw files."""
import csv
import logging
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from threading import Lock

import bhavcopy

_lock = Lock()
_SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    exchange TEXT, day TEXT, modified INTEGER, PRIMARY KEY(exchange, day));
CREATE TABLE IF NOT EXISTS prices (
    exchange TEXT, day TEXT, isin TEXT, symbol TEXT, price REAL,
    PRIMARY KEY(exchange, day, isin)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ticker ON prices(exchange, symbol, day);
CREATE INDEX IF NOT EXISTS security ON prices(exchange, isin, day);
"""


def history(folder, exchange, symbol, cutoff):
    if exchange not in ("NSE", "BSE") or not isinstance(symbol, str) or not 0 < len(symbol) <= 64:
        return []
    reports = folder / "bhavcopy"
    if not reports.is_dir():
        return []
    first = (cutoff - timedelta(days=380)).isoformat()
    with _lock, closing(sqlite3.connect(folder / "closes.sqlite3")) as db:
        db.executescript(_SCHEMA)
        known = dict(db.execute("SELECT day,modified FROM imports WHERE exchange=?", (exchange,)))
        for path in sorted(reports.glob(exchange + "????????.csv")):
            if not re.fullmatch(r"[0-9]{8}", path.stem[3:]):
                continue
            try:
                stamp = path.stem[3:]
                day = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:]))
                key = day.isoformat()
                if key < first or day > cutoff:
                    continue
                modified = path.stat().st_mtime_ns
                if known.get(key) == modified:
                    continue
                rows = bhavcopy.parse(path.read_bytes(), exchange, day)
            except (ValueError, KeyError, OSError, csv.Error, AttributeError):
                logging.warning("Skipped invalid price report %s", path.name)
                continue
            with db:
                db.execute("DELETE FROM prices WHERE exchange=? AND day=?", (exchange, key))
                db.executemany("INSERT INTO prices VALUES (?,?,?,?,?)",
                               ((exchange, key, isin, ticker, price)
                                for isin, (_, price, ticker) in rows.items()))
                db.execute("INSERT OR REPLACE INTO imports VALUES (?,?,?)", (exchange, key, modified))
        with db:
            db.execute("DELETE FROM prices WHERE exchange=? AND day<?", (exchange, first))
            db.execute("DELETE FROM imports WHERE exchange=? AND day<?", (exchange, first))
        # Resolve the most recent matching symbol, then follow only that security.
        last = db.execute("""SELECT isin FROM prices WHERE exchange=? AND symbol=?
                           AND day BETWEEN ? AND ? ORDER BY day DESC LIMIT 1""",
                          (exchange, symbol, first, cutoff.isoformat())).fetchone()
        if not last:
            return []
        return list(db.execute("""SELECT day,price FROM prices WHERE exchange=? AND isin=?
                                AND day BETWEEN ? AND ? ORDER BY day""",
                               (exchange, last[0], first, cutoff.isoformat())))
