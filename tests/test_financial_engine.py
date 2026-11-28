"""Regression checks for grounding, split isolation and the fine-tuning gate."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from financial_model import NewsAnalysis, StockReport, omit_unverified_report_sections, validate_answer
from financial_training.prepare import Example, prepare, read_examples, write_dataset
from financial_training.train import check_gate
from model_inference import generation_contract

FIXTURES = Path("financial_training/examples.synthetic.jsonl")
TRAIN, VALIDATION = date(2023, 12, 31), date(2024, 12, 31)


class TestFinancialEngine(unittest.TestCase):
    def setUp(self):
        self.rows = read_examples(FIXTURES)

    def test_prepared_fixture_has_separate_splits_and_cannot_authorize_training(self):
        splits = prepare(self.rows, TRAIN, VALIDATION, allow_synthetic=True)
        self.assertEqual([len(rows) for rows in splits.values()], [18, 15, 15])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            write_dataset(splits, path)
            baseline, review = path / "baseline.json", path / "review.json"
            baseline.write_text("{}", encoding="utf-8")
            review.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Synthetic"):
                check_gate(path, baseline, review, "a" * 40)

    def test_rejects_cross_split_duplicate_and_lookahead(self):
        original = self.rows[0]
        copied = next(row for row in self.rows if row.published.year == 2025).model_copy(
            update={"id": "cross-split-copy", "request": original.request})
        with self.assertRaisesRegex(ValueError, "near duplicate"):
            prepare(self.rows + [copied], TRAIN, VALIDATION, allow_synthetic=True)
        payload = original.model_dump()
        payload["request"]["evidence"][0]["timestamp"] = "2026-01-01T12:30:00+05:30"
        with self.assertRaisesRegex(ValueError, "postdates"):
            Example.model_validate(payload)

    def test_rejects_fabricated_numbers_and_unsupported_market_impact(self):
        row = self.rows[0]
        altered = row.expected.model_copy(update={"summary": "Profit rose 999%."})
        with self.assertRaisesRegex(ValueError, "numbers absent"):
            validate_answer(altered.model_dump_json(), NewsAnalysis, row.request)
        altered = row.expected.model_copy(update={"potential_impact": "positive"})
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            validate_answer(altered.model_dump_json(), NewsAnalysis, row.request)

    def test_model_outputs_only_unresolved_fields(self):
        row = self.rows[0]
        schema, fixed = generation_contract(NewsAnalysis, row.request, "news")
        self.assertEqual(fixed["sources"], ["item"])
        self.assertEqual(fixed["data_timestamp"], row.request.data_timestamp)
        self.assertEqual(fixed["potential_impact"], "uncertain")
        self.assertNotIn("sources", schema["required"])
        self.assertIn("news_sentiment", schema["required"])
        second = row.request.evidence[0].model_copy(update={"id": "letter"})
        multiple = row.request.model_copy(update={"evidence": [*row.request.evidence, second]})
        schema, fixed = generation_contract(NewsAnalysis, multiple, "news")
        self.assertNotIn("sources", fixed)
        self.assertEqual(schema["properties"]["sources"]["items"]["enum"], ["item", "letter"])

    def test_research_keeps_grounded_sections_and_omits_unsupported_figures(self):
        row = next(row for row in self.rows if row.task == "research")
        altered = row.expected.model_copy(update={"valuation": "P/E was 999.",
                                                   "risks": ["The P/E is 18.", "Debt was INR 999 crore."]})
        cleaned = omit_unverified_report_sections(altered.model_dump_json(), row.request)
        answer = validate_answer(cleaned, StockReport, row.request)
        self.assertIn("omitted", answer.valuation)
        self.assertEqual(answer.risks, ["The P/E is 18."])


if __name__ == "__main__":
    unittest.main()
