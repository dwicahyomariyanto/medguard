"""Re-score a recorded run offline: same model outputs, current parsing and verifier code.

Every LLM response lives in a cassette (results/llm_runs/cassettes/<label>.jsonl),
so a change to parsing, normalisation or the verifier can be measured on exactly
the same model output without calling the model again.

Usage:
    python -m evals.rescore --cassette results/llm_runs/cassettes/qwen2.5-3b-golden.jsonl \
        --model qwen2.5:3b --cases evals/data/golden/cases.jsonl --out results/llm_runs/rescore/<name>
"""

from __future__ import annotations

import argparse
from pathlib import Path

from evals.harness import load_cases
from evals.run_eval import evaluate, summary_markdown
from evals.run_request import select
from medguard.lexicon import load_lexicon
from medguard.llm import CassetteClient, LLMResponse


class _Offline:
    def __init__(self, model: str) -> None:
        self.model = model

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        raise RuntimeError("request not in cassette")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cassette", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--cases", required=True)
    ap.add_argument("--per-category", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--variants", default="B0,B1,B2,B3,B4")
    ap.add_argument("--out", required=True)
    ap.add_argument("--note", default="offline re-score")
    args = ap.parse_args()
    lex = load_lexicon()
    cases = select(load_cases(Path(args.cases), lex), args.limit, args.per_category)
    client = CassetteClient(_Offline(args.model), Path(args.cassette))
    summary = evaluate(
        cases,
        [v.strip() for v in args.variants.split(",")],
        client,
        lex,
        Path(args.out),
        model_label=args.model,
        cases_file=args.cases,
        note=args.note,
    )
    print(summary_markdown(summary))


if __name__ == "__main__":
    main()
