"""Load test.  locust -f scripts/locustfile.py --host http://localhost:8080 -u 50 -r 10 -t 2m --headless

Needs MEDGUARD_KEY (summarizer role). Set RATE_LIMIT_PER_MIN high on the server
under test, or the limiter (correctly) answers 429.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

from locust import HttpUser, between, task

CASES = [json.loads(line) for line in Path("evals/data/golden/cases.jsonl").read_text().splitlines() if line.strip()]


class Summarizer(HttpUser):
    wait_time = between(0.5, 2)

    @task
    def summarize(self) -> None:
        c = random.choice(CASES)
        self.client.post(
            "/v1/summaries",
            headers={"x-api-key": os.environ["MEDGUARD_KEY"]},
            json={"patient_id": c["patient_id"], "bundle": c["bundle"], "note": c["note"], "purpose": "summarization"},
            name="/v1/summaries",
        )
