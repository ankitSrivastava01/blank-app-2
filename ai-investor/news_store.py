"""Persist daily news snapshots in SQLite with optional Cloudflare D1 backup."""

import json
import logging
import os
import re
import sqlite3
from functools import lru_cache
from time import monotonic

import requests

from investo_store import database, snapshot


LOG = logging.getLogger(__name__)
TABLE = "investo_news_snapshots"
COMPANY_PREFIX = "news:company:"
_retry_at = 0.0


def d1_config():
    account = os.getenv("INVESTO_D1_ACCOUNT_ID", "").strip()
    database_id = os.getenv("INVESTO_D1_DATABASE_ID", "").strip()
    token = os.getenv("INVESTO_D1_API_TOKEN", "").strip()
    if not all((account, database_id, token)):
        return None
    if not re.fullmatch(r"[a-f0-9]{32}", account, re.I) or not re.fullmatch(
        r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", database_id, re.I
    ):
        raise ValueError("Invalid Cloudflare D1 account or database identifier.")
    return f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database_id}/query", token


def d1_query(url, token, sql, params):
    with requests.post(url, json={"sql": sql, "params": params},
                       headers={"Authorization": f"Bearer {token}"}, timeout=(3, 8),
                       allow_redirects=False) as response:
        response.raise_for_status()
        envelope = response.json()
    results = envelope.get("result")
    if not envelope.get("success") or not results or not results[0].get("success"):
        raise ValueError("Cloudflare D1 rejected the query.")
    return results[0]["results"]


@lru_cache(maxsize=1)
def ensure_table(url, token):
    d1_query(url, token, f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        name TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched TEXT NOT NULL
    )""", [])


def remote_rows(sql, params):
    global _retry_at
    if monotonic() < _retry_at:
        return None
    try:
        config = d1_config()
        if not config:
            return None
        ensure_table(*config)
        return d1_query(*config, sql, params)
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        _retry_at = monotonic() + 60
        LOG.warning("Cloudflare D1 news storage is unavailable (%s).", type(exc).__name__)
        return None


def read_snapshot(key):
    try:
        saved, _ = snapshot(key)
        if saved is not None:
            return saved
    except (OSError, sqlite3.Error, ValueError):
        LOG.warning("Could not read a local news snapshot.")
    rows = remote_rows(f"SELECT payload, fetched FROM {TABLE} WHERE name = ?", [key])
    if not rows:
        return {}
    saved = json.loads(rows[0]["payload"])
    try:
        with database() as db:
            db.execute("INSERT OR IGNORE INTO snapshots VALUES (?, ?, ?)",
                       (key, rows[0]["payload"], rows[0]["fetched"]))
    except (OSError, sqlite3.Error):
        LOG.warning("Could not cache a saved news snapshot locally.")
    return saved


def save_snapshot(key, payload):
    try:
        _, fetched = snapshot(key, payload)
    except (OSError, sqlite3.Error, ValueError):
        LOG.warning("Could not save a local news snapshot.")
        return
    remote_rows(f"""INSERT INTO {TABLE} (name, payload, fetched) VALUES (?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET payload=excluded.payload, fetched=excluded.fetched
        WHERE excluded.fetched >= {TABLE}.fetched""",
        [key, json.dumps(payload, ensure_ascii=False, allow_nan=False), fetched])


def active_companies(cutoff):
    criteria = "name >= ? AND name < ? AND fetched >= ?"
    params = [COMPANY_PREFIX, "news:company;", cutoff]
    remote = remote_rows(f"SELECT name, payload FROM {TABLE} WHERE {criteria}", params) or []
    with database() as db:
        local = db.execute(f"SELECT name, payload FROM snapshots WHERE {criteria}", params).fetchall()
    by_name = {row["name"]: row["payload"] for row in [*remote, *local]}
    return [json.loads(value)["company"] for value in by_name.values()]
