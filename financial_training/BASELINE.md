# Financial engine baseline report

The held-out split contains 14 fictional news examples and one fictional stock report, dated in 2025. It exercises all 14 news categories. The labels are authored fixtures and still need independent review. These measurements describe a software smoke test on one local Windows CPU.

| System | Sentiment accuracy (14 news cases) | Macro-F1 | Structured outputs accepted (15 cases) | Median latency | P95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Headline keywords | 9/14 (64.3%) | 0.592 | 14/15 | 0.07 ms | 1.75 ms |
| Untuned Qwen3 4B Instruct Q4, initial integration | 0/14 accepted | 0.000 | 0/15 | 26.4 s | 64.1 s |

The heuristic serves news only and abstained on the stock report. Qwen returned a response on every case, and the strict validator rejected eight invalid citation lists and seven changed publication or price timestamps. These scores include rejected responses as abstentions. Ollama reported 3,888,675,552 resident bytes and zero VRAM.

The revised runtime attaches observed company identity, timestamps, single-source citations and unavailable headline impact fields after generation. For multiple sources it restricts the generation schema to the available evidence IDs. The result still passes the same identity, citation and number checks before display.

In a targeted retest with one case from each sentiment class and one research case, the revised Qwen runtime classified all three headlines correctly and produced four of four validated responses. Median latency was 21.0 seconds and P95 was 46.0 seconds. Those four cases came from the initial evaluation split and verify the grounding fix only.

## Remaining validation

- Run the revised engine against a rights-cleared, human-reviewed chronological corpus. Review numeric attribution, unsupported causal claims, summary factuality, exchange identity and stale information before approving model behavior.
- Run an untuned Hugging Face baseline on the pinned base revision using the complete real validation split. The Ollama smoke test cannot authorize adapter training.
- ProsusAI FinBERT weights carry a non-commercial license. The benchmark requires rights clearance for this project before running that checkpoint. [FinBERT model weights license](https://huggingface.co/ProsusAI/finbert)
- Evaluate any adapter against the frozen real test split after completing the dataset and baseline reviews.
