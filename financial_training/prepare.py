"""Validate source rights, isolate events, and materialize chronological splits."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from financial_model import Contract, NewsAnalysis, ResearchInput, StockReport, validate_answer


class Example(Contract):
    id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    published: datetime
    source_reference: str = Field(min_length=1)
    usage_basis: str = Field(min_length=1)
    reviewed_by: str | None = None
    synthetic: bool = False
    task: Literal["news", "research"]
    request: ResearchInput
    expected: NewsAnalysis | StockReport

    @model_validator(mode="after")
    def source_integrity(self):
        if self.published.utcoffset() is None:
            raise ValueError("Publication time must include an offset")
        contract = NewsAnalysis if self.task == "news" else StockReport
        validate_answer(self.expected.model_dump_json(), contract, self.request)
        for evidence in self.request.evidence:
            if evidence.timestamp:
                stamp = datetime.fromisoformat(evidence.timestamp)
                if stamp.date() > self.published.date() or (
                        stamp.utcoffset() is not None and stamp > self.published):
                    raise ValueError("Evidence postdates the example")
        return self


def read_examples(path):
    return [Example.model_validate_json(line) for line in Path(path).read_text(encoding="utf-8-sig").splitlines()
            if line.strip()]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare(examples, train_until, validation_until, *, allow_synthetic=False):
    if train_until >= validation_until:
        raise ValueError("Cutoffs must be in chronological order")
    splits = {name: [] for name in ("train", "validation", "test")}
    seen_ids, groups, postings = set(), {}, defaultdict(list)
    for row in sorted(examples, key=lambda item: (item.published, item.id)):
        if row.id in seen_ids:
            raise ValueError(f"Duplicate example ID {row.id}")
        seen_ids.add(row.id)
        if not allow_synthetic and (row.synthetic or not row.reviewed_by or not row.source_reference.startswith("https://")):
            raise ValueError(f"Example {row.id} needs human review and a source URL")
        day = row.published.date()
        split = "train" if day <= train_until else "validation" if day <= validation_until else "test"
        for group in (("event", row.event_id), ("source", row.source_reference)):
            if groups.setdefault(group, split) != split:
                raise ValueError(f"Cross-split event or source: {row.id}")
        for item in row.request.evidence:
            # Shared listing metadata is deliberate. Check all substantive evidence independently.
            tokens = re.findall(r"\w+", item.text.casefold())
            if item.id == "listing" or not tokens:
                continue
            width = min(4, len(tokens))
            shingles = {tuple(tokens[i:i + width]) for i in range(len(tokens) - width + 1)}
            checked = set()
            for gram in shingles:
                for other_id, other_split, other in postings[gram]:
                    if other_split == split or other_id in checked:
                        continue
                    checked.add(other_id)
                    if len(shingles & other) / len(shingles | other) >= 0.75:
                        raise ValueError(f"Cross-split near duplicate: {row.id}, {other_id}")
                postings[gram].append((f"{row.id}:{item.id}", split, shingles))
        splits[split].append(row)
    if any(not rows for rows in splits.values()):
        raise ValueError("All three chronological splits must be populated")
    return splits


def write_dataset(splits, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"split_hashes": {}, "counts": {}, "synthetic": any(row.synthetic for rows in splits.values() for row in rows)}
    for name, rows in splits.items():
        path = output / f"{name}.jsonl"
        path.write_text("".join(row.model_dump_json() + "\n" for row in rows), encoding="utf-8")
        manifest["split_hashes"][name] = sha(path)
        manifest["counts"][name] = len(rows)
    (output / "example.schema.json").write_text(json.dumps(Example.model_json_schema(), indent=2), encoding="utf-8")
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--train-until", type=date.fromisoformat, required=True)
    cli.add_argument("--validation-until", type=date.fromisoformat, required=True)
    cli.add_argument("--allow-synthetic", action="store_true")
    args = cli.parse_args()
    write_dataset(prepare(read_examples(args.input), args.train_until, args.validation_until,
                          allow_synthetic=args.allow_synthetic), args.output)


if __name__ == "__main__":
    main()
