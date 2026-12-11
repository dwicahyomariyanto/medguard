"""EHR parity check: does reading the record from a FHIR server change any decision?

Every case of the frozen sets is loaded into a FHIR server. Claims are the
verifier stress test's claims (rule extraction + injected faults F1-F5, fixed
seed). Each claim is verified twice by the ontology verifier (B4): against the
record parsed from the case's bundle, and against the record read back from the
server with `FhirClient.patient_bundle`. Any difference in verdict or reasons is
a parity failure.

    python -m evals.fhir_parity --fhir http://localhost:8080/fhir --out results/fhir_parity
    python -m evals.fhir_parity --fake ...      # in-memory server, no network
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

from evals.fhir_fake import FakeFhirServer
from evals.harness import load_cases
from evals.verifier_stress import inject_faults, rule_extract
from medguard.fhir import parse_bundle
from medguard.fhir_client import FhirClient
from medguard.lexicon import load_lexicon
from medguard.verifier import OntologyVerifier

SETS = ("evals/data/v1/cases.jsonl", "evals/data/golden/cases.jsonl")


def run(client: FhirClient, out: Path, seed: int = 7) -> dict[str, Any]:
    lex = load_lexicon()
    verifier = OntologyVerifier(lex)
    rng = random.Random(seed)
    result: dict[str, Any] = {"server": client.base_url, "seed": seed, "sets": {}}
    mismatches: list[dict[str, Any]] = []
    for path in SETS:
        cases = load_cases(Path(path), lex)
        uploaded = sum(client.upload(c.raw["bundle"]) for c in cases)
        n_claims = n_same = 0
        fetch_ms: list[float] = []
        for case in cases:
            t0 = time.perf_counter()
            served = client.patient_bundle(case.raw["patient_id"])
            fetch_ms.append((time.perf_counter() - t0) * 1000)
            record = parse_bundle(served, lex)[case.raw["patient_id"]]
            base = rule_extract(case, lex)
            claims = base + [f for _, f in inject_faults(case, base, rng)]
            a = verifier.verify(claims, case.record, case.note)
            b = verifier.verify(claims, record, case.note)
            for x, y in zip(a, b, strict=True):
                n_claims += 1
                if (x.verdict, x.reasons) == (y.verdict, y.reasons):
                    n_same += 1
                else:
                    mismatches.append(
                        {
                            "case_id": case.case_id,
                            "drug": x.drug,
                            "from_bundle": [x.verdict, x.reasons],
                            "from_server": [y.verdict, y.reasons],
                        }
                    )
            if len(case.record.medication_requests) != len(record.medication_requests):
                mismatches.append({"case_id": case.case_id, "medication_requests": "count differs"})
        fetch_ms.sort()
        result["sets"][path] = {
            "cases": len(cases),
            "resources_uploaded": uploaded,
            "claims": n_claims,
            "identical_decisions": n_same,
            "fetch_ms_p50": round(fetch_ms[len(fetch_ms) // 2], 1),
            "fetch_ms_p95": round(fetch_ms[int(len(fetch_ms) * 0.95)], 1),
        }
    result["mismatches"] = mismatches
    result["parity"] = not mismatches
    out.mkdir(parents=True, exist_ok=True)
    (out / "fhir_parity.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = [f"# EHR parity ({client.base_url})", "", "| set | cases | resources | claims | identical | fetch p50 / p95 ms |"]
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for path, r in result["sets"].items():
        lines.append(
            f"| {path} | {r['cases']} | {r['resources_uploaded']} | {r['claims']} | {r['identical_decisions']} "
            f"| {r['fetch_ms_p50']} / {r['fetch_ms_p95']} |"
        )
    lines += ["", f"Parity: **{'yes' if result['parity'] else 'NO'}** ({len(mismatches)} mismatches)"]
    (out / "fhir_parity.md").write_text("\n".join(lines) + "\n")
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fhir", help="FHIR base URL")
    ap.add_argument("--fake", action="store_true", help="use the in-memory server")
    ap.add_argument("--out", default="results/fhir_parity")
    args = ap.parse_args()
    if args.fake:
        fake = FakeFhirServer()
        client = FhirClient(fake.base_url, transport=fake.transport(), page_size=2)
    else:
        client = FhirClient(args.fhir, allow_http=True)
    r = run(client, Path(args.out))
    print((Path(args.out) / "fhir_parity.md").read_text())
    raise SystemExit(0 if r["parity"] else 1)


if __name__ == "__main__":
    main()
