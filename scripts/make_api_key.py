"""Create an API key and the config entry that stores only its SHA-256 hash.

    python scripts/make_api_key.py --id ehr-gateway --role summarizer --purpose summarization
    python scripts/make_api_key.py --id dr-weber --role reviewer --patients pt-0001,pt-0002
    python scripts/make_api_key.py --id audit --role auditor --merge infra/api_keys.local.json

The plaintext key is printed once. Store it in your secret manager.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--role", required=True, choices=["summarizer", "reviewer", "engineer", "auditor"])
    ap.add_argument("--patients", default="", help="comma-separated patient ids, or * (reviewers)")
    ap.add_argument("--purpose", action="append", default=[])
    ap.add_argument("--merge", default="", help="JSON file to add the entry to")
    args = ap.parse_args()

    key = "mg_" + secrets.token_urlsafe(32)
    entry = {"id": args.id, "role": args.role}
    if args.patients:
        entry["patients"] = [p.strip() for p in args.patients.split(",") if p.strip()]
    if args.purpose:
        entry["purposes"] = args.purpose
    digest = hashlib.sha256(key.encode()).hexdigest()

    if args.merge:
        path = Path(args.merge)
        data = json.loads(path.read_text()) if path.exists() else {}
        data[digest] = entry
        path.write_text(json.dumps(data, indent=2) + "\n")
        print(f"added {args.id} to {path}")
    else:
        print(json.dumps({digest: entry}, indent=2))
    print(f"\nAPI key for {args.id} (shown once): {key}")


if __name__ == "__main__":
    main()
