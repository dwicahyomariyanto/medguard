"""Request runner: OpenAI-compatible wire format, resumable cassettes, early stop on repeated errors."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from evals.harness import load_cases
from evals.run_eval import evaluate
from evals.run_request import select
from medguard.lexicon import load_lexicon
from medguard.llm import CassetteClient, OpenAICompatClient
from medguard.rules_client import RuleBasedClient


def _fake_server(fail: bool = False) -> tuple[httpx.Client, list]:
    rules, seen = RuleBasedClient(), []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["authorization"] == "Bearer test-key"
        if fail:
            return httpx.Response(401, json={"error": "invalid key"})
        msgs = body["messages"]
        json_mode = body.get("response_format", {}).get("type") == "json_object"
        text = rules.complete(msgs[0]["content"], msgs[1]["content"], json_mode=json_mode).text
        return httpx.Response(
            200, json={"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}}
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_select_is_stratified_and_deterministic():
    lex = load_lexicon()
    cases = load_cases(Path("evals/data/v1/cases.jsonl"), lex)
    picked = select(cases, 0, 2)
    assert len(picked) == 2 * len({c.category for c in cases})
    assert [c.case_id for c in picked] == [c.case_id for c in select(cases, 0, 2)]


def test_cassette_makes_runs_resumable(tmp_path):
    lex = load_lexicon()
    cases = load_cases(Path("evals/data/golden/cases.jsonl"), lex)[:3]
    http, seen = _fake_server()
    model = OpenAICompatClient("fake-model", base_url="https://fake/v1", api_key="test-key", http=http)
    first = CassetteClient(model, tmp_path / "c.jsonl")
    s1 = evaluate(cases, ["B0", "B4"], first, lex, tmp_path / "run1", model_label="fake", cases_file="golden", log_path=None)
    assert first.calls == 6 and len(seen) == 6  # B0 + extraction per case
    second = CassetteClient(model, tmp_path / "c.jsonl")
    s2 = evaluate(cases, ["B0", "B4"], second, lex, tmp_path / "run2", model_label="fake", cases_file="golden", log_path=None)
    assert second.calls == 0 and len(seen) == 6
    assert s1["variants"]["B4"]["unsafe_claim_rate"] == s2["variants"]["B4"]["unsafe_claim_rate"]
    assert (tmp_path / "run2" / "summary.md").read_text().startswith("# fake")


def test_repeated_errors_stop_the_run(tmp_path):
    import os

    os.environ["MEDGUARD_LLM_ATTEMPTS"] = "1"
    try:
        lex = load_lexicon()
        cases = load_cases(Path("evals/data/golden/cases.jsonl"), lex)
        http, _ = _fake_server(fail=True)
        model = OpenAICompatClient("fake-model", base_url="https://fake/v1", api_key="test-key", http=http)
        s = evaluate(
            cases,
            ["B4"],
            CassetteClient(model, tmp_path / "c.jsonl"),
            lex,
            tmp_path / "r",
            model_label="fake",
            cases_file="golden",
            max_consecutive_errors=3,
            log_path=None,
        )
    finally:
        del os.environ["MEDGUARD_LLM_ATTEMPTS"]
    assert s["stopped_early"] and s["n_cases"] == 3
