"""Package recorded model output for the web demo.

The demo replays real responses recorded during the evaluation (cassettes), so it
needs no API key and costs nothing to run, and every output shown is exactly what
the model produced in the measured runs.

Selected: all 15 golden cases + the first v1 case of each category, for the
models that have recordings for them.

    python scripts/build_demo_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

from medguard import prompts
from medguard.llm import request_key
from medguard.ontology import ClinicalNote

CASSETTES = Path("results/llm_runs/cassettes")
OUT = Path("src/medguard/data/demo")
MODELS = {
    "openai/gpt-oss-120b": ["gpt-oss-120b-low-golden", "gpt-oss-120b-low-v1-strat8"],
    "openai/gpt-oss-20b": ["gpt-oss-20b-low-golden", "gpt-oss-20b-low-v1-strat8"],
    "qwen2.5:3b": ["qwen2.5-3b-golden", "qwen2.5-3b-v1-strat4"],
}


def _cases() -> list[dict]:
    golden = [json.loads(line) for line in Path("evals/data/golden/cases.jsonl").read_text().splitlines() if line.strip()]
    v1 = [json.loads(line) for line in Path("evals/data/v1/cases.jsonl").read_text().splitlines() if line.strip()]
    first: dict[str, dict] = {}
    for c in v1:
        first.setdefault(c["category"], c)
    return golden + [first[k] for k in sorted(first)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = _cases()
    recordings: dict[str, dict] = {}
    for model, labels in MODELS.items():
        rec: dict[str, dict] = {}
        for label in labels:
            for line in (CASSETTES / f"{label}.jsonl").read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    rec[r["key"]] = r
        recordings[model] = rec

    out_cassette = []
    available: dict[str, list[str]] = {}
    for c in cases:
        note = ClinicalNote(id=f"{c['case_id']}-note", patient_id=c["patient_id"], text=c["note"])
        for model in MODELS:
            k_b0 = request_key(model, prompts.SYSTEM_SUMMARY_B0, prompts.user_summary_b0(note), False)
            k_ex = request_key(model, prompts.SYSTEM_EXTRACT, prompts.user_extract(note), True)
            if k_b0 in recordings[model] and k_ex in recordings[model]:
                out_cassette += [recordings[model][k_b0], recordings[model][k_ex]]
                available.setdefault(c["case_id"], []).append(model)
    demo_cases = [
        {
            "case_id": c["case_id"],
            "category": c["category"],
            "patient_id": c["patient_id"],
            "note": c["note"],
            "bundle": c["bundle"],
            "labels": c["labels"],
            "models": available.get(c["case_id"], []),
        }
        for c in cases
        if available.get(c["case_id"])
    ]
    (OUT / "cases.json").write_text(json.dumps(demo_cases, indent=1, sort_keys=True) + "\n")
    (OUT / "recordings.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in out_cassette))
    print(f"{len(demo_cases)} cases, {len(out_cassette)} recorded responses, prompt {prompts.prompt_hash()}")


if __name__ == "__main__":
    main()
