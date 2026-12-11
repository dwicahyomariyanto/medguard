"""Public demo: replays recorded output for every packaged case, never calls a model, never shows unsafe B4 claims."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from medguard import demo, prompts
from medguard.api.app import create_app
from medguard.rules_client import RuleBasedClient
from medguard.service import MedGuardService
from medguard.store import Store

UNSAFE = {"must not be listed", "not taken by this patient", "wrong dose"}


def test_demo_recordings_match_current_prompts():
    # if a prompt changes, the recorded responses no longer apply: rebuild with scripts/build_demo_data.py
    assert prompts.prompt_hash() == "630d474f80e4"


def test_every_packaged_case_replays_and_b4_shows_nothing_unsafe():
    cases = demo.list_cases()
    assert len(cases) == 27
    for c in cases:
        for m in c["models"]:
            r = demo.run_case(c["case_id"], m)
            assert r["b4"]["error"] is None
            assert not [x for x in r["b4"]["claims"] if x["shown"] and x["status"] == "active" and x["truth"] in UNSAFE]


def test_featured_cases_are_real_failures_of_the_unverified_model():
    featured = [c for c in demo.list_cases() if c["unverified_failed_for"]]
    assert featured
    c = featured[0]
    r = demo.run_case(c["case_id"], c["unverified_failed_for"][0])
    assert any(x["truth"] in UNSAFE for x in r["b0"]["claims"] + r["b2"]["claims"])


@pytest.fixture()
def client(tmp_path):
    svc = MedGuardService(Store(f"sqlite:///{tmp_path}/d.db", "demo"), RuleBasedClient())
    return TestClient(create_app(service=svc, keys={}, rate_per_minute=5))


def test_demo_endpoints_need_no_key_and_are_rate_limited(client):
    c = client
    assert "MedGuard" in c.get("/").text
    cases = c.get("/demo/api/cases").json()
    first = cases[0]
    r = c.get("/demo/api/run", params={"case_id": first["case_id"], "model": first["models"][0]})
    assert r.status_code == 200 and r.json()["note"]
    assert c.get("/demo/api/run", params={"case_id": "nope", "model": "x"}).status_code == 404
    codes = [c.get("/demo/api/cases").status_code for _ in range(40)]
    assert 429 in codes


def test_demo_page_renders_text_only(client):
    html = client.get("/").text
    assert "innerHTML" not in html  # model output is inserted with textContent only


def test_api_endpoints_still_require_keys(client):
    assert client.get("/v1/reviews").status_code == 401


def test_static_build_writes_every_case_and_flags_static_mode(tmp_path):
    from scripts.build_static_demo import build

    n = build(tmp_path / "site", "abcdef1234")
    assert n == sum(len(c["models"]) for c in demo.list_cases())
    html = (tmp_path / "site/index.html").read_text()
    assert 'window.MEDGUARD_STATIC = {"commit": "abcdef1"}' in html
    assert "sdk: static" in (tmp_path / "site/README.md").read_text()
    assert len(list((tmp_path / "site/data/runs").glob("*.json"))) == n
