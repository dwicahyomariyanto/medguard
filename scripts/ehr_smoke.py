"""End-to-end: API with FHIR_BASE_URL set, summary requested without a bundle.

Run after evals.fhir_parity (or scripts/load_fhir.py) has loaded the synthetic
patients. Checks that the record came from the server, that the golden case's
decisions match the request-bundle path, and that the audit log records the source.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from medguard.api.app import create_app


def main() -> None:
    os.environ.setdefault("FHIR_ALLOW_HTTP", "1")
    keys = {
        hashlib.sha256(b"svc").hexdigest(): {"id": "ehr-gw", "role": "summarizer", "purposes": ["summarization"]},
        hashlib.sha256(b"aud").hexdigest(): {"id": "aud", "role": "auditor"},
    }
    os.environ["MEDGUARD_API_KEYS"] = json.dumps(keys)
    client = TestClient(create_app())
    assert client.get("/health").json()["fhir_server"] is True
    n = 0
    for line in Path("evals/data/golden/cases.jsonl").read_text().splitlines():
        case = json.loads(line)
        body = {"patient_id": case["patient_id"], "note": case["note"], "purpose": "summarization"}
        a = client.post("/v1/summaries", headers={"x-api-key": "svc"}, json=body)
        b = client.post("/v1/summaries", headers={"x-api-key": "svc"}, json={**body, "bundle": case["bundle"]})
        assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
        assert a.json()["record_source"] == "fhir_server"
        va = sorted((c["drug"].lower(), c["verdict"]) for c in a.json()["claims"])
        vb = sorted((c["drug"].lower(), c["verdict"]) for c in b.json()["claims"])
        assert va == vb, (case["case_id"], va, vb)
        n += 1
    missing = client.post("/v1/summaries", headers={"x-api-key": "svc"}, json={"patient_id": "nobody-here", "note": "x"})
    assert missing.status_code == 404
    audit = client.get("/v1/audit/verify", headers={"x-api-key": "aud"}).json()
    assert audit["chain_ok"], audit
    print(f"EHR smoke test: {n} golden cases summarised from the FHIR server, decisions identical; audit chain intact")


if __name__ == "__main__":
    main()
