"""Content-addressed sentiment cache and batch processing."""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor

from financial_model import SCHEMA_VERSION, NewsAnalysis, validate_answer
from investo_store import snapshot
from model_inference import model_name
from sentiment_analyzer import classify_news


def analysis_cache(key, payload=None):
    dsn = os.getenv("FINANCIAL_CACHE_DATABASE_URL")
    if not dsn:
        return snapshot(key, payload)[0]
    import psycopg

    with psycopg.connect(dsn, connect_timeout=4) as db:
        db.execute("CREATE TABLE IF NOT EXISTS financial_news_cache (key TEXT PRIMARY KEY, payload JSONB NOT NULL)")
        if payload is None:
            row = db.execute("SELECT payload FROM financial_news_cache WHERE key=%s", (key,)).fetchone()
            return row[0] if row else None
        db.execute("INSERT INTO financial_news_cache VALUES (%s, %s::jsonb) "
                   "ON CONFLICT (key) DO UPDATE SET payload=EXCLUDED.payload", (key, json.dumps(payload)))
        return payload


def process_news(request, *, remote=True):
    version = f"{SCHEMA_VERSION}:{model_name()}:{os.getenv('FINANCIAL_INFERENCE_URL') if remote else 'local'}"
    key = "news-llm:" + hashlib.sha256((version + request.model_dump_json()).encode()).hexdigest()
    saved = analysis_cache(key)
    if saved:
        return validate_answer(json.dumps(saved), NewsAnalysis, request)
    answer = classify_news(request, remote=remote)
    analysis_cache(key, answer.model_dump())
    return answer


def process_batch(requests, *, remote=True):
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(lambda request: process_news(request, remote=remote), requests))
