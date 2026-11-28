# InvestoAI financial research engine

## Model and licensing

| Candidate | Role and decision |
| --- | --- |
| Qwen3-4B-Instruct-2507 | Selected for financial instruction tuning and structured research. The model card lists Apache-2.0. The untuned Ollama Q4 build uses about 2.5 GB of disk. The small, non-thinking instruction model is suitable for a first CPU inference trial and CUDA LoRA/QLoRA. [Model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Ollama builds](https://registry.ollama.com/library/qwen3/tags) |
| Phi-4-mini-instruct | MIT-licensed alternative for a head-to-head run on the same frozen split if Qwen falls short. [Model card](https://huggingface.co/microsoft/Phi-4-mini-instruct) |
| Llama-3.2-3B-Instruct | Lightweight alternative under Meta’s custom commercial license and acceptable-use policy. Qwen was selected for the simpler licensing path. [Model card](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct) |
| ProsusAI/finbert | Dedicated three-class baseline candidate. The model card licenses the weights under CC BY-NC-SA 4.0 and identifies the Financial PhraseBank as separately licensed under CC BY-NC-SA 3.0. The code has an Apache license. A commercial deployment or commercially scoped evaluation requires separate rights clearance. The evaluation command accepts documented checkpoint permission and a pinned revision. [Licensing notice](https://github.com/ProsusAI/finBERT/blob/master/README.md) · [Model card](https://huggingface.co/ProsusAI/finbert) |

## Dataset and review

`financial_training/examples.synthetic.jsonl` contains 48 original, labeled fixtures with a chronological 18/15/15 split. They cover all 14 news categories, three financial research cases, and three longer article excerpts that illustrate why a story’s tone can differ from its possible impact. Every example carries a publication date, event group, source reference, usage basis, timestamped evidence and a structured expected answer. Fixtures describe fictional events. No real articles or filings were imported into the training corpus.

```sh
python -m financial_training.prepare financial_training/examples.synthetic.jsonl .cache/financial-demo --train-until 2023-12-31 --validation-until 2024-12-31 --allow-synthetic
python -m financial_training.evaluate .cache/financial-demo/test.jsonl --backend heuristic --output .cache/financial-demo/heuristic-test.json
ollama pull qwen3:4b-instruct
python -m financial_training.evaluate .cache/financial-demo/test.jsonl --backend ollama --output .cache/financial-demo/qwen3-test.json
```

Preparation exports separate train, validation and test JSONL files, a JSON Schema and a hash manifest. It checks event and source references across splits, detects near-duplicates by shared word shingles, and rejects evidence dated later than the example. Give syndicated or paraphrased coverage the same event ID even when the text differs. Keep historical facts as they were known on the publication date, including original restatements and corporate-action timing.

For a real corpus, use a usage-rights record for each source and an independent reviewer for the financial facts, labels, company identity and impact rationale. Cover different sectors, exchange filings, mixed sentiment, ambiguous tickers and corrections. Human review should sample paraphrases the lexical duplicate check may miss. Confirm rights separately for training, caching and public display. [NSE data usage and sharing policy](https://betanseapi.nseindia.com/static/market-data/nse-data-policy) · [BSE data services](https://marketdata.bseindia.com/)

## Baseline and fine-tuning

See the [baseline report](financial_training/BASELINE.md) for the measured smoke-test results and grounding findings.

The evaluator reports sentiment accuracy, macro-F1, per-class precision/recall, schema and evidence-check pass rate, exact company/ticker match, expected number-token recall, and latency. The Ollama backend also records reported resident model and VRAM bytes when available. The company and ticker are supplied by the listing directory for these cases, so exact match measures identity preservation. Number-token checks do not establish that a figure was assigned to the right item, period or unit. The per-example reports support human audits of factual consistency and unsupported claims.

Grade a frozen report with `python -m financial_training.review report.json audit.json reviewed-report.json`. The audit carries the source `report_sha256` and a `reviews` array. Each review supplies `id`, `reviewer`, `factual_consistency`, `hallucination`, and `numeric_attribution_correct` (null when no numeric claim applies). Report coverage alongside the rates.

Use the full validation split on a pinned Hugging Face base checkpoint before training. Reserve the final real test split for comparing the untouched base, adapter and approved FinBERT sentiment run. Choose acceptance thresholds before comparing the adapter against the held-out test set.

```sh
python -m pip install -r requirements-training.txt
python -m financial_training.evaluate data/reviewed/validation.jsonl --backend transformers --revision BASE_COMMIT_SHA --output .cache/baseline.json
python -m financial_training.train --dataset data/reviewed --baseline .cache/baseline.json --review data/review.json --revision BASE_COMMIT_SHA --output .cache/financial-adapter --method qlora
```

The review JSON must include `model_revision`, `manifest_sha256`, `baseline_sha256`, `reviewed_by`, `dataset_rights_reference`, `model_license_reference`, `baseline_review_reference` and `metric_review_reference`. With those records present, the training command checks the approved split hashes and baseline before importing the training stack. It runs training only with an explicit `--execute`. It saves an adapter and records provenance. Evaluate the saved adapter with `--backend transformers --adapter .cache/financial-adapter/adapter`. [TRL supervised fine-tuning](https://huggingface.co/docs/trl/sft_trainer)

## Runtime and deployment

- In InvestoAI, select a stock and open **AI guidance** for cited observations from the configured model. **News** can classify a selected headline. **Stocks → Compare stocks** compares up to five listings with dates and sources.
- Retrieval reuses existing delayed prices, volumes, reported financial metrics, NSE and BSE filings and company-specific headlines. RBI and SEBI feed entries are identified as market-wide context. The engine labels cached fallbacks and keeps unavailable figures blank. This release retrieves headline and filing metadata plus company financial metrics. An approved full-text news or document corpus can be submitted to the private API as dated evidence. [RBI RSS directory](https://rbi.org.in/Scripts/rss.aspx) · [SEBI RSS](https://www.sebi.gov.in/rss.html)
- The output contract checks the listing identity, source IDs, timestamp and whether stated numbers appear in cited evidence. Company reports omit observations with figures outside their cited sources and display retrieved figures separately. The contract leaves uncalibrated sentiment confidence empty and holds headline-only impact at uncertain. The heuristic fallback is labeled explicitly. No model output implies a probability of future returns.
- Local use starts Ollama separately. The app defaults to `qwen3:4b-instruct` and allows `FINANCIAL_MODEL` and `OLLAMA_URL` overrides. Inference requests run in a bounded background pool. The app does not automatically fall back to a paid API for these features.
- Keep the existing Render web service and `investoai.in` as the UI. For an independently hosted CPU/GPU runtime, install both dependency files in a service environment, run Ollama privately, and start the API with `python -m uvicorn financial_api:app --host 127.0.0.1 --port 8600` behind an HTTPS proxy. Set `FINANCIAL_INFERENCE_URL` and the matching private `FINANCIAL_INFERENCE_TOKEN` on the UI. The API exposes `/health`, `/research`, `/news`, and `/news/batch` for up to eight items. All inference routes require the bearer token.
- Size the inference host separately from the UI. The baseline allocated about 3.9 GB for the loaded CPU model and context, before the operating system and API overhead. Use the recorded timings to decide when a GPU or scheduled batch processing is worthwhile.
- Set `FINANCIAL_CACHE_DATABASE_URL` and install `requirements-inference.txt` on processes using PostgreSQL. The database user needs access to the `financial_news_cache` table and permission to initialize it. The SQLite cache remains the local default. Reuse cached classifications while the article, schema and model identity remain the same.
