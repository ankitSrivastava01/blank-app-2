"""Optional private FastAPI inference service."""

import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import Field

from financial_model import Contract, NewsAnalysis, ResearchInput, StockReport
from model_inference import generate
from news_processor import process_batch, process_news

app = FastAPI(title="InvestoAI Financial Inference", docs_url=None, redoc_url=None, openapi_url=None)


def authorize(authorization: str = Header(default="")):
    token = os.getenv("FINANCIAL_INFERENCE_TOKEN")
    if not token or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Invalid service credentials")


class Batch(Contract):
    articles: list[ResearchInput] = Field(min_length=1, max_length=8)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/news", response_model=NewsAnalysis, dependencies=[Depends(authorize)])
def news(request: ResearchInput):
    try:
        return process_news(request, remote=False)
    except Exception as exc:
        raise HTTPException(502, "News inference unavailable") from exc


@app.post("/research", response_model=StockReport, dependencies=[Depends(authorize)])
def research(request: ResearchInput):
    try:
        return generate("research", request, StockReport, remote=False)
    except Exception as exc:
        raise HTTPException(502, "Research inference unavailable") from exc


@app.post("/news/batch", response_model=list[NewsAnalysis], dependencies=[Depends(authorize)])
def news_batch(request: Batch):
    try:
        return process_batch(request.articles, remote=False)
    except Exception as exc:
        raise HTTPException(502, "Batch inference unavailable") from exc
