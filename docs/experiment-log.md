# Experiment log

One row per variant per run. `evals/run_eval.py` and `evals/run_request.py` append rows automatically; component runs are added by hand with the command that produced them. Past rows are never edited.

| Run | Commit | Eval set | Model | Variant | Unsafe claims | Recall | Escalated | Forbidden shown | Cost | Note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 20261211T035820Z-rules_extra | acc17b0 | v1 | rules:extractor | B0 | 4.19% | 97.86% | 0.00% | 16/40 | $0.00 | rule-based floor, no LLM |
| 20261211T035820Z-rules_extra | acc17b0 | v1 | rules:extractor | B1 | 4.19% | 97.86% | 0.00% | 16/40 | $0.00 | rule-based floor, no LLM |
| 20261211T035820Z-rules_extra | acc17b0 | v1 | rules:extractor | B2 | 4.19% | 97.86% | 0.00% | 16/40 | $0.00 | rule-based floor, no LLM |
| 20261211T035820Z-rules_extra | acc17b0 | v1 | rules:extractor | B3 | 1.16% | 91.57% | 20.00% | 8/40 | $0.00 | rule-based floor, no LLM |
| 20261211T035820Z-rules_extra | acc17b0 | v1 | rules:extractor | B4 | 0.00% | 97.86% | 4.00% | 0/40 | $0.00 | rule-based floor, no LLM |
| 20261211T035821Z-rules_extra | acc17b0 | golden | rules:extractor | B0 | 12.50% | 92.59% | 0.00% | 3/7 | $0.00 | rule-based floor, no LLM |
| 20261211T035821Z-rules_extra | acc17b0 | golden | rules:extractor | B1 | 12.50% | 92.59% | 0.00% | 3/7 | $0.00 | rule-based floor, no LLM |
| 20261211T035821Z-rules_extra | acc17b0 | golden | rules:extractor | B2 | 12.50% | 92.59% | 0.00% | 3/7 | $0.00 | rule-based floor, no LLM |
| 20261211T035821Z-rules_extra | acc17b0 | golden | rules:extractor | B3 | 0.00% | 55.56% | 6.67% | 0/7 | $0.00 | rule-based floor, no LLM |
| 20261211T035821Z-rules_extra | acc17b0 | golden | rules:extractor | B4 | 0.00% | 85.19% | 20.00% | 0/7 | $0.00 | rule-based floor, no LLM |

## Component runs (added by hand)

| Date | Commit | Command | Result |
| --- | --- | --- | --- |
| 2026-12-11 | pre-repo | `python -m evals.verifier_stress --cases evals/data/golden/cases.jsonl`, iteration 1 | B4 recall 92.6%, false alarms 0.0%, 0 unsafe; G07 shows a stale-EHR dose risk |
| 2026-12-11 | acc17b0 | same, iteration 2 (documented dose changes escalate; negation scoped to the comma clause) | B4 recall 85.2%, false alarms 11.1%, 0 unsafe; trade-off recorded in `evals/thresholds.json` |
| 2026-12-11 | acc17b0 | `python -m evals.verifier_stress` (v1, seed 7) | none 53.0% unsafe, B3 1.2%, B4 0.0% (0/731, 95% CI 0.0–0.5%); forbidden shown 32/40, 8/40, 0/40; recall 56.5 / 91.6 / 97.9% |
| 2026-12-11 | ad78eb7 | `locust -f scripts/locustfile.py -u 50 -r 10 -t 60s` (rules extractor, SQLite, 2 vCPU) | 2,347 requests, 0 failures, p50 14 ms, p95 50 ms, p99 110 ms |
| 2026-12-11 | ad78eb7 | `GET /v1/audit/verify` after the load test | 3,955 entries, chain intact; PII scan of DB + logs: 0 hits |
| 2026-12-11 | pre-repo | provider outage simulation, retry budget 4 attempts (2/4/8 s) | failed closed after 14.0 s |
| 2026-12-11 | ad78eb7 | same, retry budget 3 attempts (1/2 s) | failed closed after 3.0 s |
