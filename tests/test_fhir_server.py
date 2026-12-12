"""EHR integration: reading the record from a FHIR server instead of the request."""

from __future__ import annotations

import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from evals.fhir_fake import FakeFhirServer
from medguard.api.app import create_app
from medguard.fhir_client import FhirClient, FhirError, PatientNotFound
from medguard.rbac import Principal, Role
from medguard.rules_client import RuleBasedClient
from medguard.service import MedGuardService
from medguard.store import Store
from tests.conftest import NOTE, make_bundle

SUMMARIZER = Principal("ehr-gateway", Role.SUMMARIZER, purposes=frozenset({"summarization"}))
AUDITOR = Principal("aud", Role.AUDITOR)


def _client(fake: FakeFhirServer, **kw) -> FhirClient:
    return FhirClient(fake.base_url, transport=fake.transport(), **kw)


@pytest.fixture()
def fake():
    f = FakeFhirServer()
    _client(f).upload(make_bundle(extra_patient=True))
    return f


def test_reads_only_the_requested_patient_with_paging(fake):
    bundle = _client(fake, page_size=2).patient_bundle("p1")
    types = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert types.count("Patient") == 1 and types.count("MedicationRequest") == 5
    assert all(e["resource"].get("id") != "mr9" for e in bundle["entry"])  # other patient's warfarin stays out
    assert sum("_offset" in r for r in fake.requests) >= 2  # followed next links


def test_same_record_as_the_request_bundle(fake, lex):
    from medguard.fhir import parse_bundle

    a = parse_bundle(make_bundle(extra_patient=True), lex)["p1"]
    b = parse_bundle(_client(fake).patient_bundle("p1"), lex)["p1"]
    key = lambda r: (r.id, r.status, r.dose, tuple(r.ingredient_ids), r.frequency_per_day)  # noqa: E731
    assert sorted(map(key, a.medication_requests), key=str) == sorted(map(key, b.medication_requests), key=str)


def test_paging_link_to_another_host_is_refused():
    f = FakeFhirServer(foreign_next=True)
    _client(f).upload(make_bundle())
    with pytest.raises(FhirError, match="another host"):
        _client(f, page_size=2).patient_bundle("p1")
    assert not any("evil.example" in r for r in f.requests)


@pytest.mark.parametrize("pid", ["../Patient", "p1?_format=xml", "p1/_history", "a" * 65, ""])
def test_patient_id_cannot_change_the_request(fake, pid):
    with pytest.raises(ValueError):
        _client(fake).patient_bundle(pid)
    assert fake.requests == ["POST http://localhost:8080/fhir"]


def test_unknown_patient_and_server_errors(fake):
    with pytest.raises(PatientNotFound):
        _client(fake).patient_bundle("nobody")
    broken = FhirClient("https://ehr.example/fhir", transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(FhirError, match="500"):
        broken.patient_bundle("p1")


def test_plain_http_only_for_localhost():
    with pytest.raises(ValueError):
        FhirClient("http://ehr.example/fhir")
    FhirClient("http://ehr.internal/fhir", allow_http=True)
    with pytest.raises(ValueError):
        FhirClient("file:///etc/passwd")


def test_bearer_token_sent():
    seen = {}

    def handler(r: httpx.Request) -> httpx.Response:
        seen["auth"] = r.headers.get("authorization")
        return httpx.Response(404)

    with pytest.raises(PatientNotFound):
        FhirClient("https://ehr.example/fhir", token="t0k", transport=httpx.MockTransport(handler)).patient_bundle("p1")
    assert seen["auth"] == "Bearer t0k"


# --- through the API ----------------------------------------------------------


def _api(tmp_path, fhir):
    store = Store(f"sqlite:///{tmp_path}/api.db", "test")
    service = MedGuardService(store, RuleBasedClient(), variant="B4", fhir=fhir)
    keys = {hashlib.sha256(b"svc").hexdigest(): SUMMARIZER, hashlib.sha256(b"aud").hexdigest(): AUDITOR}
    return TestClient(create_app(service=service, keys=keys, rate_per_minute=30))


def _post(client, body):
    return client.post("/v1/summaries", headers={"x-api-key": "svc"}, json={"purpose": "summarization", **body})


def test_summary_from_fhir_server_matches_summary_from_request(tmp_path, fake):
    client = _api(tmp_path, _client(fake))
    assert client.get("/health").json()["fhir_server"] is True
    from_ehr = _post(client, {"patient_id": "p1", "note": NOTE})
    from_req = _post(client, {"patient_id": "p1", "note": NOTE, "bundle": make_bundle(True)})
    assert from_ehr.status_code == 200, from_ehr.text
    assert from_ehr.json()["record_source"] == "fhir_server" and from_req.json()["record_source"] == "request"
    verdicts = lambda r: sorted((c["drug"].lower(), c["verdict"], tuple(c["reasons"])) for c in r.json()["claims"])  # noqa: E731
    assert verdicts(from_ehr) == verdicts(from_req)
    audit = client.get("/v1/audit", headers={"x-api-key": "aud"}).json()
    assert {"fhir_server", "request"} <= {e["details"].get("record_source") for e in audit if e["action"] == "summary_created"}


def test_api_errors(tmp_path, fake):
    assert _post(_api(tmp_path, None), {"patient_id": "p1", "note": NOTE}).status_code == 422  # no bundle, no server
    client = _api(tmp_path, _client(fake))
    assert _post(client, {"patient_id": "nobody", "note": NOTE}).status_code == 404
    assert _post(client, {"patient_id": "../x", "note": NOTE}).status_code == 422
    down = FhirClient("https://ehr.example/fhir", transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert _post(_api(tmp_path, down), {"patient_id": "p1", "note": NOTE}).status_code == 502


def test_access_checked_before_the_ehr_is_read(tmp_path, fake):
    client = _api(tmp_path, _client(fake))
    n = len(fake.requests)
    r = client.post(
        "/v1/summaries", headers={"x-api-key": "svc"}, json={"patient_id": "p1", "note": NOTE, "purpose": "marketing"}
    )
    assert r.status_code == 403 and len(fake.requests) == n
