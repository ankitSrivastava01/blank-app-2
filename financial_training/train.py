"""Review-gated LoRA/QLoRA training. Never loads weights until all gates pass."""

import argparse
import json
import re
from datetime import date
from pathlib import Path

from financial_model import MODEL_ID, NewsAnalysis, StockReport
from financial_training.prepare import prepare, read_examples, sha
from model_inference import generation_contract, generation_prompt


def check_gate(directory, baseline_file, review_file, revision):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    baseline = json.loads(baseline_file.read_text(encoding="utf-8"))
    review = json.loads(review_file.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Pin an exact Hugging Face base revision.")
    if manifest["synthetic"] or baseline.get("synthetic"):
        raise ValueError("Synthetic smoke fixtures cannot authorize training.")
    if (review.get("model_revision") != revision or review.get("baseline_sha256") != sha(baseline_file)
            or review.get("manifest_sha256") != sha(directory / "manifest.json")):
        raise ValueError("Review is not tied to this revision, dataset manifest and baseline report.")
    for field in ("dataset_rights_reference", "model_license_reference", "baseline_review_reference",
                  "metric_review_reference", "reviewed_by"):
        if not review.get(field):
            raise ValueError(f"Missing approval evidence: {field}")
    splits = {}
    for name in ("train", "validation", "test"):
        path = directory / f"{name}.jsonl"
        if manifest["split_hashes"][name] != sha(path):
            raise ValueError(f"Dataset hash changed for {name}")
        splits[name] = read_examples(path)
    checked = prepare(sum(splits.values(), []), max(row.published.date() for row in splits["train"]),
                      max(row.published.date() for row in splits["validation"]))
    if any({row.id for row in checked[name]} != {row.id for row in splits[name]} for name in splits):
        raise ValueError("Dataset is not chronologically separated.")
    if not (baseline.get("model") == MODEL_ID and baseline.get("revision") == revision
            and not baseline.get("adapter") and baseline.get("complete_split")
            and baseline.get("split_sha256") == manifest["split_hashes"]["validation"]
            and baseline.get("macro_f1") is not None and baseline.get("json_and_grounding_pass_rate") is not None):
        raise ValueError("An untuned full validation baseline for the pinned model is required.")
    return splits


def training_record(row):
    prompt = generation_prompt(row.task, row.request)
    contract = NewsAnalysis if row.task == "news" else StockReport
    schema, fixed = generation_contract(contract, row.request, row.task)
    prompt[-1]["content"] += "\nReturn JSON matching this schema: " + json.dumps(schema)
    return {"prompt": prompt, "completion": [{"role": "assistant",
                                             "content": row.expected.model_dump_json(exclude=set(fixed))}]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--review", type=Path, required=True)
    cli.add_argument("--revision", required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--method", choices=["lora", "qlora"], default="qlora")
    cli.add_argument("--execute", action="store_true")
    args = cli.parse_args()
    try:
        splits = check_gate(args.dataset, args.baseline, args.review, args.revision)
    except (ValueError, OSError, KeyError) as exc:
        cli.error(str(exc))
    if not args.execute:
        print("All review gates passed. No training executed.")
        return
    if args.output.exists():
        cli.error("Choose a new output directory.")

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        cli.error("Training requires a CUDA GPU. CPU inference remains supported separately.")
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quantization = (BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                      bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype)
                    if args.method == "qlora" else None)
    kwargs = {"revision": args.revision, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, **kwargs)
    records = {}
    for split in ("train", "validation"):
        records[split] = []
        for row in splits[split]:
            record = training_record(row)
            tokens = tokenizer.apply_chat_template(record["prompt"] + record["completion"],
                                                    tokenize=True, return_dict=False)
            if len(tokens) > 4096:
                cli.error(f"Example {row.id} exceeds the training token budget.")
            records[split].append(record)
    model = AutoModelForCausalLM.from_pretrained(MODEL_ID, **kwargs, use_safetensors=True,
                                                 torch_dtype=dtype, quantization_config=quantization,
                                                 device_map={"": 0})
    model.config.use_cache = False
    trainer = SFTTrainer(
        model=model, processing_class=tokenizer,
        train_dataset=Dataset.from_list(records["train"]),
        eval_dataset=Dataset.from_list(records["validation"]),
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=.05, target_modules="all-linear", task_type="CAUSAL_LM"),
        args=SFTConfig(output_dir=str(args.output), max_length=4096, completion_only_loss=True,
                       num_train_epochs=1, per_device_train_batch_size=1, per_device_eval_batch_size=1,
                       gradient_accumulation_steps=8, gradient_checkpointing=True, learning_rate=1e-4,
                       eval_strategy="epoch", save_strategy="epoch", bf16=dtype == torch.bfloat16,
                       fp16=dtype == torch.float16, seed=42, report_to="none"),
    )
    trainer.train()
    trainer.save_model(str(args.output / "adapter"))
    (args.output / "provenance.json").write_text(json.dumps({
        "model": MODEL_ID, "revision": args.revision, "method": args.method, "trained_on": date.today().isoformat(),
        "split_hashes": {name: sha(args.dataset / f"{name}.jsonl") for name in splits},
        "baseline_sha256": sha(args.baseline), "review_sha256": sha(args.review),
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
