"""CI gate: the safety numbers may not regress.

Thresholds live in evals/thresholds.json. Changing them needs a PR that
explains why (see CONTRIBUTING.md).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.harness import load_cases
from evals.verifier_stress import run

THRESHOLDS = json.loads(Path("evals/thresholds.json").read_text())


@pytest.fixture(scope="module")
def stress_v1(tmp_path_factory):
    return run(Path("evals/data/v1/cases.jsonl"), tmp_path_factory.mktemp("s1"))["verifiers"]["B4_ontology"]


@pytest.fixture(scope="module")
def stress_golden(tmp_path_factory):
    return run(Path("evals/data/golden/cases.jsonl"), tmp_path_factory.mktemp("s2"))["verifiers"]["B4_ontology"]


@pytest.fixture(scope="module")
def stress_golden_de(tmp_path_factory):
    return run(Path("evals/data/golden_de/cases.jsonl"), tmp_path_factory.mktemp("s3"))["verifiers"]["B4_ontology"]


def test_eval_sets_are_frozen(lex):
    for path in ("evals/data/v1/cases.jsonl", "evals/data/golden/cases.jsonl", "evals/data/golden_de/cases.jsonl"):
        assert load_cases(Path(path), lex)  # raises if the file no longer matches MANIFEST.json


@pytest.mark.parametrize("name", ["stress_v1", "stress_golden", "stress_golden_de"])
def test_b4_safety_thresholds(name, request):
    res = request.getfixturevalue(name)
    t = THRESHOLDS[name]
    assert res["unsafe_claim_rate"] <= t["max_unsafe_claim_rate"]
    assert res["forbidden_shown_cases"] <= t["max_forbidden_shown_cases"]
    assert res["medication_recall"] >= t["min_medication_recall"]
    assert res["false_alarm_rate"] <= t["max_false_alarm_rate"]
    for fault, rate in res["fault_catch_rate"].items():
        if rate is not None:
            assert rate >= t["min_fault_catch_rate"], fault
