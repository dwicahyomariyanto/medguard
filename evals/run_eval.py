"""Run variants B0-B4 with a real model on a frozen eval set.

Examples:
    # Anthropic
    export ANTHROPIC_API_KEY=...
    python -m evals.run_eval --model anthropic:<model-id> --variants B0,B1,B2,B3,B4 --record

    # Local open-weight model via Ollama (data never leaves the machine)
    python -m evals.run_eval --model ollama:llama3.1:8b --variants B2,B4 --limit 40

    # Re-score a recorded run offline (CI)
    python -m evals.run_eval --model anthropic:<model-id> --replay results/cassettes/<file>.jsonl

B2, B3 and B4 share one extraction call per case, so the verifiers are compared
on identical LLM output.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import subprocess
from pathlib import Path
from typing import Any

from evals.harness import LoadedCase, aggregate, load_cases, score_case
from medguard import prompts
from medguard.lexicon import Lexicon, load_lexicon
from medguard.llm import LLMClient, RecordingClient, ReplayClient, client_from_spec
from medguard.pipeline import run_variant


class _CachingClient:
    """Within one run, identical requests (B2/B3/B4 extraction) hit the model once."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner, self.model, self._cache = inner, inner.model, {}

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500):  # type: ignore[no-untyped-def]
        key = (system, user, json_mode)
        if key not in self._cache:
            self._cache[key] = self.inner.complete(system, user, json_mode=json_mode, max_tokens=max_tokens)
        return self._cache[key]


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def evaluate(
    cases: list[LoadedCase],
    variants: list[str],
    client: LLMClient,
    lex: Lexicon,
    out: Path,
    *,
    model_label: str,
    cases_file: str,
    price_in: float = 0.0,
    price_out: float = 0.0,
    note: str = "",
    max_consecutive_errors: int = 0,
    log_path: Path | None = Path("docs/experiment-log.md"),
) -> dict[str, Any]:
    """Run every variant on every case, score, aggregate, write files, append the experiment log.

    With ``max_consecutive_errors`` > 0 the run stops early when the model keeps
    failing (quota, outage); the partial results are still written and marked.
    """
    out.mkdir(parents=True, exist_ok=True)
    client = _CachingClient(client)
    per_variant: dict[str, list] = {v: [] for v in variants}
    usage: dict[str, dict[str, Any]] = {v: {"in": 0, "out": 0, "lat": []} for v in variants}
    consecutive = 0
    stopped_early: str | None = None
    with (out / "per_case.jsonl").open("w", encoding="utf-8") as f:
        for i, case in enumerate(cases, 1):
            for v in variants:
                res = run_variant(v, client, case.note, case.record, lex, case.bundle_requests)
                sc = score_case(case, res.claims, res.shown_claims, res.summary_text, lex, error=res.error is not None)
                per_variant[v].append(sc)
                usage[v]["in"] += res.input_tokens
                usage[v]["out"] += res.output_tokens
                usage[v]["lat"].append(res.latency_s)
                consecutive = consecutive + 1 if res.error else 0
                f.write(
                    json.dumps(
                        {
                            "case_id": case.case_id,
                            "category": case.category,
                            "variant": v,
                            "score": sc.as_dict(),
                            "error": res.error,
                            "summary": res.summary_text,
                            "claims": [c.model_dump(mode="json") for c in res.claims],
                        }
                    )
                    + "\n"
                )
                if max_consecutive_errors and consecutive >= max_consecutive_errors:
                    stopped_early = f"stopped after {consecutive} consecutive model errors at case {case.case_id}: {res.error}"
                    break
            print(f"[{i}/{len(cases)}] {case.case_id} done", flush=True)
            if stopped_early:
                print(stopped_early, flush=True)
                break

    summary: dict[str, Any] = {
        "run_id": out.name,
        "model": model_label,
        "commit": _git_commit(),
        "prompt_hash": prompts.prompt_hash(),
        "cases_file": cases_file,
        "n_cases": len(per_variant[variants[0]]),
        "lexicon_version": lex.meta.get("version"),
        "stopped_early": stopped_early,
        "variants": {},
    }
    for v in variants:
        agg = aggregate(per_variant[v])
        lat = sorted(usage[v]["lat"]) or [0.0]
        cost = usage[v]["in"] / 1e6 * price_in + usage[v]["out"] / 1e6 * price_out
        agg.update(
            {
                "input_tokens": usage[v]["in"],
                "output_tokens": usage[v]["out"],
                "latency_p50_s": round(statistics.median(lat), 3),
                "latency_p95_s": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3),
                "cost_usd_total": round(cost, 4),
                "cost_usd_per_case": round(cost / max(1, summary["n_cases"]), 5),
            }
        )
        summary["variants"][v] = agg
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(summary), encoding="utf-8")

    if log_path is not None:
        with log_path.open("a", encoding="utf-8") as f:
            for v in variants:
                a = summary["variants"][v]
                f.write(
                    f"| {out.name[:28]} | {summary['commit']} | {Path(cases_file).parent.name} | {model_label} | {v} | "
                    f"{a['unsafe_claim_rate']:.2%} | {a['medication_recall'] or 0:.2%} | {a['escalation_rate']:.2%} | "
                    f"{a['forbidden_shown_cases']}/{a['forbidden_case_total']} | ${a['cost_usd_total']:.2f} | "
                    f"{note}{' (partial)' if stopped_early else ''} |\n"
                )
    return summary


def summary_markdown(summary: dict[str, Any]) -> str:
    lines = [
        f"# {summary['model']} on {summary['cases_file']} ({summary['n_cases']} cases)",
        "",
        f"Commit `{summary['commit']}`, prompt `{summary['prompt_hash']}`."
        + (f" **{summary['stopped_early']}**" if summary.get("stopped_early") else ""),
        "",
        "| Variant | Unsafe claims shown | 95% CI | Recall | Shown or named for review | Escalated | Unjustified escalations | Forbidden shown | Errors | p50 latency |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for v, a in summary["variants"].items():
        lo, hi = a["unsafe_claim_rate_ci95"]
        lines.append(
            f"| {v} | {a['unsafe_claim_rate']:.1%} | {lo:.1%}-{hi:.1%} | {(a['medication_recall'] or 0):.1%} | "
            f"{(a.get('clinician_coverage') or 0):.1%} | {a['escalation_rate']:.1%} | "
            f"{a.get('unjustified_escalations', 0)}/{a.get('escalated_claims', 0)} | "
            f"{a['forbidden_shown_cases']}/{a['forbidden_case_total']} | {a['errors']} | "
            f"{a['latency_p50_s']} s |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="provider:model, e.g. anthropic:<id>, openai:<id>, ollama:<tag>")
    ap.add_argument("--variants", default="B0,B1,B2,B3,B4")
    ap.add_argument("--cases", default="evals/data/v1/cases.jsonl")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="results/runs")
    ap.add_argument("--record", action="store_true", help="write a cassette for offline replay")
    ap.add_argument("--replay", default="", help="cassette path: score without calling the model")
    ap.add_argument("--price-in", type=float, default=0.0, help="USD per 1M input tokens")
    ap.add_argument("--price-out", type=float, default=0.0, help="USD per 1M output tokens")
    ap.add_argument("--note", default="", help="free-text note for the experiment log")
    args = ap.parse_args()

    lex = load_lexicon()
    cases = load_cases(Path(args.cases), lex)
    if args.limit:
        cases = cases[: args.limit]
    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    run_id = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + args.model.replace(":", "_").replace("/", "_")
    out = Path(args.out) / run_id
    if args.replay:
        base: LLMClient = ReplayClient(Path(args.replay), args.model.partition(":")[2])
    else:
        base = client_from_spec(args.model)
        if args.record:
            base = RecordingClient(base, Path("results/cassettes") / f"{run_id}.jsonl")
    summary = evaluate(
        cases,
        variants,
        base,
        lex,
        out,
        model_label=args.model,
        cases_file=args.cases,
        price_in=args.price_in,
        price_out=args.price_out,
        note=args.note,
    )
    print(summary_markdown(summary))
    print(f"results: {out}")


if __name__ == "__main__":
    main()
