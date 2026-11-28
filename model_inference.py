"""Request bounded, schema-constrained inference from Ollama or the private API."""

import json
import os
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import requests

from financial_model import OLLAMA_MODEL, StockReport, messages, omit_unverified_report_sections, validate_answer

_slots = BoundedSemaphore(2)


def model_name():
    return os.getenv("FINANCIAL_MODEL", OLLAMA_MODEL)


def generation_contract(contract, request, task):
    """Keep known metadata out of the model's generated output."""
    fixed = {"company": request.company, "ticker": request.ticker, "data_timestamp": request.data_timestamp}
    if len(request.evidence) == 1:
        fixed["sources"] = [request.evidence[0].id]
    if task == "news":
        fixed["sentiment_confidence"] = None
        if request.headline_only:
            fixed.update(potential_impact="uncertain", impact_severity=None)
    schema = contract.model_json_schema()
    for field in fixed:
        schema["properties"].pop(field, None)
    schema["required"] = [field for field in schema["required"] if field not in fixed]
    if "sources" in schema["properties"]:
        schema["properties"]["sources"]["items"]["enum"] = [item.id for item in request.evidence]
    return schema, fixed


def generation_prompt(task, request):
    chat = messages(task, request)
    chat[0]["content"] += (" The server fills known metadata. Keep every explanation brief. "
                          "For any sources field, output only the exact evidence IDs, never titles or URLs.")
    if task == "research":
        chat[0]["content"] += (" Use one short sentence per section, at most two items per list. "
                              "Use qualitative wording in the report. Do not repeat numeric figures or dates "
                              "in narrative fields. The interface displays exact figures and dates separately.")
    return chat


def bind_metadata(raw, fixed):
    values = json.loads(raw)
    if not isinstance(values, dict):
        raise ValueError("Inference must return a JSON object")
    return json.dumps({**values, **fixed}, ensure_ascii=False)


def generate(task, request, contract, *, remote=True):
    endpoint = os.getenv("FINANCIAL_INFERENCE_URL") if remote else None
    inference_url = endpoint or os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    parsed = urlsplit(inference_url)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or parsed.username or parsed.password:
        raise ValueError("Inference requires HTTPS or local HTTP.")
    headers = {}
    if endpoint:
        token = os.getenv("FINANCIAL_INFERENCE_TOKEN")
        if not token:
            raise ValueError("Missing private inference service token.")
        headers["Authorization"] = f"Bearer {token}"
        url = f"{inference_url.rstrip('/')}/{task}"
        body = request.model_dump()
    else:
        url = f"{inference_url.rstrip('/')}/api/chat"
        schema, fixed = generation_contract(contract, request, task)
        body = {"model": model_name(), "messages": generation_prompt(task, request), "stream": False, "format": schema,
                "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 650}}
    with _slots, requests.Session() as session:
        if local:
            session.trust_env = False
        response = session.post(url, json=body, headers=headers,
                                timeout=(4, 180 if task == "research" else 120), allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"Inference service returned HTTP {response.status_code}")
        if endpoint:
            raw = response.text
        else:
            raw = bind_metadata(response.json()["message"]["content"], fixed)
            if contract is StockReport:
                raw = omit_unverified_report_sections(raw, request)
    return validate_answer(raw, contract, request)
