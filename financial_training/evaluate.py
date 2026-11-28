"""Measure model behavior on a frozen chronological split without training."""

import argparse
import json
import math
import os
import statistics
import time
from pathlib import Path

import requests

from financial_model import MODEL_ID, NewsAnalysis, StockReport, numeric_tokens, validate_answer
from financial_training.prepare import read_examples, sha
from model_inference import bind_metadata, generate, generation_contract, generation_prompt, model_name
from sentiment_analyzer import headline_baseline

LABELS = ("positive", "negative", "neutral")


def unstructured_baseline(args):
    if args.backend == "heuristic":
        return lambda row, _: headline_baseline(row.request) if row.task == "news" else None
    if args.backend == "ollama":
        return lambda row, contract: generate(row.task, row.request, contract, remote=False)
    if args.backend == "finbert":
        if not args.approved_weights or not args.revision:
            raise ValueError("FinBERT requires a documented weights permission and pinned revision.")
        from transformers import pipeline

        classify = pipeline("text-classification", model="ProsusAI/finbert", revision=args.revision,
                            trust_remote_code=False, model_kwargs={"use_safetensors": True})
        return lambda row, _: classify(row.request.evidence[0].text, truncation=True)[0]["label"].lower() if row.task == "news" else None
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if not args.revision:
        raise ValueError("Hugging Face evaluation requires a pinned revision.")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=args.revision, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(MODEL_ID, revision=args.revision, trust_remote_code=False,
                                                 use_safetensors=True, device_map="auto", torch_dtype="auto")
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
    model.eval()

    def predict(row, contract):
        chat = generation_prompt(row.task, row.request)
        schema, fixed = generation_contract(contract, row.request, row.task)
        chat[-1]["content"] += "\nReturn JSON matching this schema: " + json.dumps(schema)
        inputs = tokenizer.apply_chat_template(chat, add_generation_prompt=True, tokenize=True,
                                               return_dict=True, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            tokens = model.generate(**inputs, do_sample=False, max_new_tokens=650)
        raw = tokenizer.decode(tokens[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return validate_answer(bind_metadata(raw, fixed), contract, row.request)

    return predict


def divided(numerator, denominator):
    return numerator / denominator if denominator else None


def evaluate(rows, predict, backend):
    details, pairs, timings = [], [], []
    valid = identifiers = needed_numbers = captured_numbers = 0
    for row in rows:
        contract = NewsAnalysis if row.task == "news" else StockReport
        start = time.perf_counter()
        try:
            result = predict(row, contract)
            if result is not None and not isinstance(result, str):
                result = validate_answer(result.model_dump_json(), contract, row.request)
        except Exception as exc:
            details.append({"id": row.id, "error": type(exc).__name__, "reason": str(exc).splitlines()[0][:150]})
            result = None
        timings.append(1000 * (time.perf_counter() - start))
        if row.task == "news":
            prediction = result if isinstance(result, str) else getattr(result, "news_sentiment", None)
            pairs.append((row.expected.news_sentiment, prediction))
        expected = row.expected.model_dump(exclude={"company", "ticker", "sources", "data_timestamp"})
        numbers = numeric_tokens(json.dumps(expected, ensure_ascii=False))
        needed_numbers += len(numbers)
        if result is not None and not isinstance(result, str):
            valid += 1
            identifiers += int(result.company == row.expected.company and result.ticker == row.expected.ticker)
            output = result.model_dump(exclude={"company", "ticker", "sources", "data_timestamp"})
            captured_numbers += len(numbers & numeric_tokens(json.dumps(output, ensure_ascii=False)))
            details.append({"id": row.id, "expected": expected, "output": result.model_dump()})
    scores = {}
    for label in LABELS:
        tp = sum(a == b == label for a, b in pairs)
        fp = sum(a != label and b == label for a, b in pairs)
        fn = sum(a == label and b != label for a, b in pairs)
        scores[label] = {"precision": divided(tp, tp + fp) or 0, "recall": divided(tp, tp + fn) or 0,
                         "f1": divided(2 * tp, 2 * tp + fp + fn) or 0, "support": tp + fn}
    structured = backend != "finbert"
    return {"examples": len(rows), "sentiment_examples": len(pairs),
            "accuracy": divided(sum(a == b for a, b in pairs), len(pairs)),
            "macro_f1": statistics.mean(score["f1"] for score in scores.values()), "per_class": scores,
            "json_and_grounding_pass_rate": divided(valid, len(rows)) if structured else None,
            "company_ticker_exact_match": divided(identifiers, len(rows)) if structured else None,
            "expected_number_token_recall": divided(captured_numbers, needed_numbers) if structured else None,
            "summary_factual_consistency_human": None, "hallucination_rate_human": None,
            "latency_ms": {"median": statistics.median(timings), "p95": sorted(timings)[math.ceil(.95 * len(timings)) - 1]},
            "details": details}


def ollama_memory():
    try:
        url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(url.rstrip("/") + "/api/ps", timeout=4)
            model = next(item for item in response.json()["models"] if item["name"] == model_name())
            return {"loaded_model_bytes": model.get("size"), "vram_bytes": model.get("size_vram")}
    except (requests.RequestException, ValueError, KeyError, StopIteration):
        return None


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("split", type=Path)
    cli.add_argument("--backend", choices=["heuristic", "ollama", "finbert", "transformers"], required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--limit", type=int)
    cli.add_argument("--revision")
    cli.add_argument("--adapter")
    cli.add_argument("--approved-weights", help="Reference to confirmed rights for the exact FinBERT weights")
    args = cli.parse_args()
    rows = read_examples(args.split)[:args.limit]
    if not rows:
        cli.error("The split is empty.")
    report = evaluate(rows, unstructured_baseline(args), args.backend)
    report.update(backend=args.backend, model=model_name() if args.backend == "ollama" else
                  {"heuristic": "headline keywords", "finbert": "ProsusAI/finbert"}.get(args.backend, MODEL_ID),
                  split_sha256=sha(args.split), split_name=args.split.name, synthetic=any(row.synthetic for row in rows),
                  complete_split=args.limit is None, revision=args.revision, adapter=args.adapter,
                  memory=ollama_memory() if args.backend == "ollama" else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "details"}))


if __name__ == "__main__":
    main()
