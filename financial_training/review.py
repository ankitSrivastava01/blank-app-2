"""Attach independent factuality and hallucination reviews to a frozen output report."""

import argparse
import json
from pathlib import Path

from pydantic import Field, StrictBool

from financial_model import Contract
from financial_training.prepare import sha


class Review(Contract):
    id: str
    reviewer: str = Field(min_length=1)
    factual_consistency: StrictBool
    hallucination: StrictBool
    numeric_attribution_correct: StrictBool | None


def apply_review(report_path, reviews_path, output_path):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    document = json.loads(reviews_path.read_text(encoding="utf-8"))
    if document["report_sha256"] != sha(report_path):
        raise ValueError("Reviews do not match this frozen report")
    cases = {row["id"] for row in report["details"] if "output" in row}
    labels = [Review.model_validate(row) for row in document["reviews"]]
    ids = {label.id for label in labels}
    if len(labels) != len(ids) or not ids <= cases or not ids:
        raise ValueError("Review IDs must be unique and belong to validated outputs")
    numeric = [row.numeric_attribution_correct for row in labels if row.numeric_attribution_correct is not None]
    report.update(summary_factual_consistency_human=sum(row.factual_consistency for row in labels) / len(labels),
                  hallucination_rate_human=sum(row.hallucination for row in labels) / len(labels),
                  financial_number_attribution_accuracy_human=sum(numeric) / len(numeric) if numeric else None,
                  human_review={"reviewed": len(labels), "validated_outputs": len(cases),
                                "source_report_sha256": sha(report_path), "labels_sha256": sha(reviews_path)})
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("report", "reviews", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    if args.output.resolve() in {args.report.resolve(), args.reviews.resolve()}:
        cli.error("Write the reviewed report to a new path.")
    apply_review(args.report, args.reviews, args.output)


if __name__ == "__main__":
    main()
