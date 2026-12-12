"""Load the synthetic eval patients into a FHIR R4 server (e.g. a local HAPI FHIR).

    docker compose up -d hapi
    python scripts/load_fhir.py --fhir http://localhost:8081/fhir

Only for test servers: the data is fictional, and resources keep their ids.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from medguard.fhir_client import FhirClient

SETS = ("evals/data/v1/cases.jsonl", "evals/data/golden/cases.jsonl")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fhir", required=True)
    args = ap.parse_args()
    client = FhirClient(args.fhir, allow_http=True)
    n = 0
    for path in SETS:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                n += client.upload(json.loads(line)["bundle"])
    print(f"{n} resources stored on {args.fhir}")


if __name__ == "__main__":
    main()
