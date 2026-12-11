"""Execute an evaluation request file on a GitHub runner.

Committing a request to `evals/requests/` on a `phase-*` branch triggers the
`LLM evaluation` workflow, which runs it where model endpoints are reachable
and commits the results back to the branch.

Request format. "auth" picks the provider:
  "ollama"        open-weight model served by Ollama on the runner (no key; the
                  workflow installs Ollama and pulls every model in "runs")
  "github_token"  GitHub Models with the workflow token
  omitted         any OpenAI-compatible base_url with the LLM_API_KEY secret
{
  "auth": "ollama",
  "timeout_s": 900,
  "list_models": false,
  "sleep_s": 2,
  "max_consecutive_errors": 6,
  "runs": [
    {"label": "qwen2.5-3b-golden", "model": "qwen2.5:3b", "variants": "B0,B1,B2,B3,B4",
     "cases": "evals/data/golden/cases.jsonl", "limit": 0, "per_category": 0}
  ]
}

"extra" (merged into every request body, e.g. {"reasoning_effort": "low"}) and
"max_tokens" (output budget) may be set per request or per run. They are not part
of the cassette key, so give each configuration its own run label.

Keys come only from environment variables (the workflow's GITHUB_TOKEN or the
LLM_API_KEY repository secret) and are never written anywhere. Every response is stored in a cassette
next to the results, so a run stopped by a quota limit resumes where it stopped
and every number can be re-scored offline.

Usage: python -m evals.run_request evals/requests/<name>.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

from evals.harness import LoadedCase, load_cases
from evals.run_eval import evaluate
from medguard.lexicon import load_lexicon
from medguard.llm import CassetteClient, OpenAICompatClient


def select(cases: list[LoadedCase], limit: int, per_category: int) -> list[LoadedCase]:
    """Deterministic subset: the first `per_category` cases of each category, then `limit`."""
    if per_category:
        seen: dict[str, int] = {}
        picked = []
        for c in cases:
            if seen.get(c.category, 0) < per_category:
                picked.append(c)
                seen[c.category] = seen.get(c.category, 0) + 1
        cases = picked
    return cases[:limit] if limit else cases


GITHUB_MODELS = "https://models.github.ai/inference"


OLLAMA = "http://localhost:11434/v1"


def _api_key(req: dict) -> str:
    """Ollama on the runner needs no key; GitHub Models uses the workflow's own
    GITHUB_TOKEN (models: read); any other provider uses the LLM_API_KEY secret."""
    if req.get("auth") == "ollama":
        return "ollama"
    if req.get("auth") == "github_token":
        return os.environ.get("GITHUB_TOKEN", "")
    return os.environ.get("LLM_API_KEY", "")


def _base_url(req: dict) -> str:
    if req.get("auth") == "ollama":
        return OLLAMA
    return req.get("base_url", GITHUB_MODELS)


def _list_models(req: dict, api_key: str) -> list[str]:
    """Best effort: a failure here is recorded, never fatal."""
    headers = {"authorization": f"Bearer {api_key}", "user-agent": "medguard-eval/0.1", "accept": "application/json"}
    url = (
        "https://models.github.ai/catalog/models" if req.get("auth") == "github_token" else _base_url(req).rstrip("/") + "/models"
    )
    try:
        r = httpx.get(url, headers=headers, timeout=60, follow_redirects=True)
        data = r.json()
    except Exception as exc:  # noqa: BLE001 - listing is informational only
        return [f"model listing failed: {type(exc).__name__}"]
    items = data.get("data", []) if isinstance(data, dict) else data
    out = []
    for m in items if isinstance(items, list) else []:
        if isinstance(m, dict):
            tier = f" | tier={m['rate_limit_tier']}" if m.get("rate_limit_tier") else ""
            out.append(f"{m.get('id')}{tier}")
    return sorted(out) or [f"HTTP {r.status_code}: no models in response"]


def main(path: Path) -> int:
    req = json.loads(path.read_text())
    api_key = _api_key(req)
    if not api_key:
        missing = "GITHUB_TOKEN (permissions: models: read)" if req.get("auth") == "github_token" else "LLM_API_KEY"
        print(f"{missing} is not available to this run.", file=sys.stderr)
        return 1
    out_root = Path("results/llm_runs") / path.stem
    out_root.mkdir(parents=True, exist_ok=True)
    if req.get("list_models"):
        models = _list_models(req, api_key)
        (out_root / "models.json").write_text(json.dumps(models, indent=2) + "\n")
        print("models:", *models, sep="\n  ")

    lex = load_lexicon()
    status = 0
    for run in req["runs"]:
        cases = select(load_cases(Path(run["cases"]), lex), run.get("limit", 0), run.get("per_category", 0))
        client = CassetteClient(
            OpenAICompatClient(
                run["model"],
                base_url=_base_url(req),
                api_key=api_key,
                timeout=float(req.get("timeout_s", 120)),
                extra=run.get("extra") or req.get("extra"),
                max_tokens=run.get("max_tokens") or req.get("max_tokens"),
            ),
            Path("results/llm_runs/cassettes") / f"{run['label']}.jsonl",  # shared across requests: resumable
            sleep_s=float(req.get("sleep_s", 0)),
        )
        summary = evaluate(
            cases,
            [v.strip() for v in run.get("variants", "B0,B1,B2,B3,B4").split(",")],
            client,
            lex,
            out_root / run["label"],
            model_label=run["model"],
            cases_file=run["cases"],
            price_in=run.get("price_in", 0.0),
            price_out=run.get("price_out", 0.0),
            note=f"request {path.stem}",
            max_consecutive_errors=int(req.get("max_consecutive_errors", 6)),
        )
        print(f"{run['label']}: {client.calls} new model calls; stopped_early={summary['stopped_early']}")
        if summary["stopped_early"]:
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
