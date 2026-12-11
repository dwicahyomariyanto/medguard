"""Send one golden-set case to a running MedGuard API and print the result.

MEDGUARD_URL=http://localhost:8080 MEDGUARD_KEY=mg_... python scripts/demo_request.py G05
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx


def main() -> None:
    case_id = sys.argv[1] if len(sys.argv) > 1 else "G05"
    cases = [json.loads(line) for line in Path("evals/data/golden/cases.jsonl").read_text().splitlines() if line.strip()]
    case = next(c for c in cases if c["case_id"] == case_id)
    r = httpx.post(
        os.environ.get("MEDGUARD_URL", "http://localhost:8080").rstrip("/") + "/v1/summaries",
        headers={"x-api-key": os.environ["MEDGUARD_KEY"]},
        json={"patient_id": case["patient_id"], "bundle": case["bundle"], "note": case["note"], "purpose": "summarization"},
        timeout=120,
    )
    r.raise_for_status()
    body = r.json()
    print("NOTE:\n" + case["note"] + "\n")
    print("SUMMARY:\n" + body["summary"] + "\n")
    for c in body["claims"]:
        dose = f"{c.get('dose_value') or ''} {c.get('dose_unit') or ''}".strip()
        print(f"  {c['verdict']:9} {c['drug']:<14} {dose:<10} {', '.join(c['reasons'])}")


if __name__ == "__main__":
    main()
