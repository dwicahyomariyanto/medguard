"""RBAC policy, audit chain integrity, API auth / limits / PII handling."""

from __future__ import annotations

import hashlib
import io
import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from medguard.api.app import create_app
from medguard.ontology import Marking
from medguard.rbac import AccessDenied, Action, Principal, Role, authorize
from medguard.rules_client import RuleBasedClient
from medguard.service import MedGuardService
from medguard.store import AuditEntry, ClaimRow, Store, SummaryRow
from tests.conftest import NOTE, make_bundle

SUMMARIZER = Principal("ehr-gateway", Role.SUMMARIZER, purposes=frozenset({"summarization"}))
REVIEWER = Principal("dr-a", Role.REVIEWER, assigned_patients=frozenset({"p1"}))
OTHER_REVIEWER = Principal("dr-b", Role.REVIEWER, assigned_patients=frozenset({"p7"}))
ENGINEER = Principal("eng", Role.ENGINEER)
AUDITOR = Principal("aud", Role.AUDITOR)


# --- policy -----------------------------------------------------------------


@pytest.mark.parametrize(
    "p,action,marking,pid,purpose,ok",
    [
        (SUMMARIZER, Action.SUMMARIZE, None, None, "summarization", True),
        (SUMMARIZER, Action.SUMMARIZE, None, None, "marketing", False),
        (REVIEWER, Action.SUMMARIZE, None, None, "summarization", False),
        (REVIEWER, Action.READ, Marking.PHI, "p1", None, True),
        (REVIEWER, Action.READ, Marking.PHI, "p2", None, False),
        (ENGINEER, Action.READ, Marking.PHI, "p1", None, False),
        (ENGINEER, Action.READ, Marking.REDACTED, None, None, True),
        (ENGINEER, Action.REVIEW, None, "p1", None, False),
        (AUDITOR, Action.READ_AUDIT, None, None, None, True),
        (ENGINEER, Action.READ_AUDIT, None, None, None, False),
        (REVIEWER, Action.REVIEW, None, "p1", None, True),
        (OTHER_REVIEWER, Action.REVIEW, None, "p1", None, False),
    ],
)
def test_policy_matrix(p, action, marking, pid, purpose, ok):
    if ok:
        authorize(p, action, marking, patient_id=pid, purpose=purpose)
    else:
        with pytest.raises(AccessDenied):
            authorize(p, action, marking, patient_id=pid, purpose=purpose)


# --- audit chain --------------------------------------------------------------


def test_audit_chain_detects_tampering(tmp_path):
    store = Store(f"sqlite:///{tmp_path}/a.db", pseudonym_key="k")
    for i in range(5):
        store.audit("dr-a", "reviewer", "approve_claim", "ExtractedClaim", f"c{i}", "p1", {"i": i})
    assert store.verify_audit_chain() == (True, None)
    with store.session() as s:
        s.execute(update(AuditEntry).where(AuditEntry.seq == 3).values(action="reject_claim"))
        s.commit()
    assert store.verify_audit_chain() == (False, 3)


def test_patient_ids_are_pseudonymised(tmp_path):
    a = Store(f"sqlite:///{tmp_path}/a.db", pseudonym_key="k1").patient_ref("p1")
    b = Store(f"sqlite:///{tmp_path}/b.db", pseudonym_key="k2").patient_ref("p1")
    assert a != b and "p1" not in a


# --- API ----------------------------------------------------------------------

KEYS = {"svc-key": SUMMARIZER, "rev-key": REVIEWER, "rev-b-key": OTHER_REVIEWER, "eng-key": ENGINEER, "aud-key": AUDITOR}


@pytest.fixture()
def api(tmp_path):
    store = Store(f"sqlite:///{tmp_path}/api.db", pseudonym_key="test")
    service = MedGuardService(store, RuleBasedClient(), variant="B4")
    keys = {hashlib.sha256(k.encode()).hexdigest(): p for k, p in KEYS.items()}
    app = create_app(service=service, keys=keys, rate_per_minute=30)
    return TestClient(app), store


PII_NOTE = NOTE + "\nContact: +49 30 1234567, erika.beispiel@example.org. Insurance KV-987654321.\nLisinopril 40 mg daily."


def _summarize(client, key="svc-key", note=PII_NOTE):
    return client.post(
        "/v1/summaries",
        headers={"x-api-key": key},
        json={"patient_id": "p1", "bundle": make_bundle(True), "note": note, "purpose": "summarization"},
    )


def test_auth_required(api):
    client, _ = api
    assert client.post("/v1/summaries", json={}).status_code in (401, 422)
    assert _summarize(client, key="wrong").status_code == 401


def test_roles_enforced_at_api(api):
    client, _ = api
    assert _summarize(client, key="rev-key").status_code == 403  # reviewers cannot trigger summaries
    assert client.get("/v1/audit/verify", headers={"x-api-key": "eng-key"}).status_code == 403


def test_summary_review_and_audit_flow(api):
    client, store = api
    r = _summarize(client)
    assert r.status_code == 200, r.text
    body = r.json()
    verdicts = {c["drug"].lower(): c["verdict"] for c in body["claims"]}
    assert verdicts["warfarin"] == "blocked"
    assert verdicts["lisinopril"] == "escalate"  # 40 mg in note vs 20 mg in EHR
    assert body["pending_review"]

    # only the assigned reviewer sees the claim
    assert client.get("/v1/reviews", headers={"x-api-key": "rev-b-key"}).json() == []
    queue = client.get("/v1/reviews", headers={"x-api-key": "rev-key"}).json()
    claim_id = queue[0]["claim_id"]
    assert (
        client.post(
            f"/v1/reviews/{claim_id}/decision", headers={"x-api-key": "rev-b-key"}, json={"action": "approve_claim"}
        ).status_code
        == 403
    )
    ok = client.post(
        f"/v1/reviews/{claim_id}/decision",
        headers={"x-api-key": "rev-key"},
        json={"action": "reject_claim", "comment": "EHR is correct, note is a typo"},
    )
    assert ok.json()["review_status"] == "rejected"

    audit = client.get("/v1/audit/verify", headers={"x-api-key": "aud-key"}).json()
    assert audit == {"chain_ok": True, "first_bad_seq": None}
    actions = [e["action"] for e in client.get("/v1/audit", headers={"x-api-key": "aud-key"}).json()]
    assert "summary_created" in actions and "reject_claim" in actions and "claim_blocked" in actions


def test_no_raw_pii_persisted_or_logged(api, caplog):
    client, store = api
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger("medguard").addHandler(handler)
    _summarize(client)
    logging.getLogger("medguard").removeHandler(handler)
    with store.session() as s:
        blobs = [json.dumps(c.data) for c in s.query(ClaimRow).all()]
        blobs += [r.summary_text for r in s.query(SummaryRow).all()]
        blobs += [json.dumps(e.details) + (e.patient_ref or "") for e in s.query(AuditEntry).all()]
    everything = "\n".join(blobs) + stream.getvalue()
    for pii in ["+49 30 1234567", "erika.beispiel@example.org", "KV-987654321", "Erika Beispiel", '"p1"']:
        assert pii not in everything, pii


def test_rate_limit(api):
    client, _ = api
    codes = [client.get("/v1/reviews", headers={"x-api-key": "eng-key"}).status_code for _ in range(35)]
    assert 429 in codes


def test_oversized_note_rejected(api):
    client, _ = api
    assert _summarize(client, note="x" * 20_001).status_code == 413


def test_health(api):
    client, _ = api
    assert client.get("/health").json()["status"] == "ok"
