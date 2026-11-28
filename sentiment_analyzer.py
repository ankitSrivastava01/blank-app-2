"""Structured news classification with an explicitly labeled headline fallback."""

import re

from financial_model import NewsAnalysis
from investo_analysis import sentiment
from model_inference import generate

CATEGORY_PATTERNS = {
    "rbi_policy": r"repo rate|monetary policy|\bRBI\b",
    "institutional_flows": r"\bFII\b|\bDII\b|foreign portfolio investors",
    "splits_bonus": r"stock split|bonus shares",
    "dividends": r"dividend",
    "m_and_a": r"merger|acquisition|takeover",
    "orders": r"order win|wins .*order|contract",
    "promoter": r"promoter|pledge",
    "governance": r"auditor|governance|fraud",
    "debt_credit": r"rating|borrowing|debt|default",
    "regulatory": r"\bSEBI\b|regulator|regulatory|penalty",
    "earnings": r"earnings|quarterly results|financial results",
    "growth": r"revenue|profit",
    "sector": r"sector|industry",
}


def headline_baseline(request):
    item = request.evidence[0]
    tone = sentiment(item.text).lower()
    category = next((key for key, pattern in CATEGORY_PATTERNS.items() if re.search(pattern, item.text, re.I)), "market")
    return NewsAnalysis(
        company=request.company, ticker=request.ticker, news_sentiment=tone, sentiment_confidence=None,
        potential_impact="uncertain", impact_severity=None, news_category=category, summary=item.text[:600],
        affected_sectors=[], positive_factors=[], negative_factors=[],
        risk_factors=["Verify the full filing or article before inferring financial impact."],
        sources=[item.id], data_timestamp=request.data_timestamp,
    )


def classify_news(request, *, remote=True):
    return generate("news", request, NewsAnalysis, remote=remote)
