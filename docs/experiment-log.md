# Experiment log

Past rows are never edited. Component and operational runs are added by hand with the command that produced them; model runs are appended automatically by `evals/run_eval.py`, `evals/run_request.py` and `evals/rescore.py` (table at the end, so appends land there).

## Component and operational runs

| Date | Commit | Command | Result |
| --- | --- | --- | --- |
| 2026-12-11 | pre-repo | `python -m evals.verifier_stress --cases evals/data/golden/cases.jsonl`, iteration 1 | B4 recall 92.6%, false alarms 0.0%, 0 unsafe; G07 shows a stale-EHR dose risk |
| 2026-12-11 | acc17b0 | same, iteration 2 (documented dose changes escalate; negation scoped to the comma clause) | B4 recall 85.2%, false alarms 11.1%, 0 unsafe; trade-off recorded in `evals/thresholds.json` |
| 2026-12-11 | acc17b0 | `python -m evals.verifier_stress` (v1, seed 7) | none 53.0% unsafe, B3 1.2%, B4 0.0% (0/731, 95% CI 0.0–0.5%); forbidden shown 32/40, 8/40, 0/40; recall 56.5 / 91.6 / 97.9% |
| 2026-12-11 | ad78eb7 | `locust -f scripts/locustfile.py -u 50 -r 10 -t 60s` (rules extractor, SQLite, 2 vCPU) | 2,347 requests, 0 failures, p50 14 ms, p95 50 ms, p99 110 ms |
| 2026-12-11 | ad78eb7 | `GET /v1/audit/verify` after the load test | 3,955 entries, chain intact; PII scan of DB + logs: 0 hits |
| 2026-12-11 | pre-repo | provider outage simulation, retry budget 4 attempts (2/4/8 s) | failed closed after 14.0 s |
| 2026-12-11 | ad78eb7 | same, retry budget 3 attempts (1/2 s) | failed closed after 3.0 s |

## Model runs

Rows for `openai/gpt-4.1-mini` are the GitHub Models smoke requests 02–03: every call returned `200 text/plain "OK"`, so all metrics are 0 (decision D1).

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
| gpt-4.1-mini-smoke | 00784e5 | golden | openai/gpt-4.1-mini | B0 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-02-smoke-retry (partial) |
| gpt-4.1-mini-smoke | 00784e5 | golden | openai/gpt-4.1-mini | B1 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-02-smoke-retry (partial) |
| gpt-4.1-mini-smoke | 00784e5 | golden | openai/gpt-4.1-mini | B2 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-02-smoke-retry (partial) |
| gpt-4.1-mini-smoke | 00784e5 | golden | openai/gpt-4.1-mini | B3 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-02-smoke-retry (partial) |
| gpt-4.1-mini-smoke | 00784e5 | golden | openai/gpt-4.1-mini | B4 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-02-smoke-retry (partial) |
| gpt-4.1-mini-smoke | 11e860f | golden | openai/gpt-4.1-mini | B0 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-03-smoke-diagnostics (partial) |
| gpt-4.1-mini-smoke | 11e860f | golden | openai/gpt-4.1-mini | B1 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-03-smoke-diagnostics (partial) |
| gpt-4.1-mini-smoke | 11e860f | golden | openai/gpt-4.1-mini | B2 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-03-smoke-diagnostics (partial) |
| gpt-4.1-mini-smoke | 11e860f | golden | openai/gpt-4.1-mini | B3 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-03-smoke-diagnostics (partial) |
| gpt-4.1-mini-smoke | 11e860f | golden | openai/gpt-4.1-mini | B4 | 0.00% | 0.00% | 0.00% | 0/0 | $0.00 | request 2026-12-11-03-smoke-diagnostics (partial) |
| qwen2.5-3b-golden | 7d956d8 | golden | qwen2.5:3b | B0 | 12.50% | 100.00% | 0.00% | 1/2 | $0.00 | request 2026-12-11-04-smoke-ollama |
| qwen2.5-3b-golden | 7d956d8 | golden | qwen2.5:3b | B1 | 12.50% | 100.00% | 0.00% | 1/2 | $0.00 | request 2026-12-11-04-smoke-ollama |
| qwen2.5-3b-golden | 7d956d8 | golden | qwen2.5:3b | B2 | 14.29% | 85.71% | 0.00% | 0/2 | $0.00 | request 2026-12-11-04-smoke-ollama |
| qwen2.5-3b-golden | 7d956d8 | golden | qwen2.5:3b | B3 | 0.00% | 14.29% | 33.33% | 0/2 | $0.00 | request 2026-12-11-04-smoke-ollama |
| qwen2.5-3b-golden | 7d956d8 | golden | qwen2.5:3b | B4 | 0.00% | 71.43% | 33.33% | 0/2 | $0.00 | request 2026-12-11-04-smoke-ollama |
| qwen2.5-3b-golden | 00f1eb3 | golden | qwen2.5:3b | B0 | 8.33% | 96.30% | 0.00% | 3/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 00f1eb3 | golden | qwen2.5:3b | B1 | 18.75% | 92.59% | 0.00% | 4/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 00f1eb3 | golden | qwen2.5:3b | B2 | 14.81% | 85.19% | 0.00% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 00f1eb3 | golden | qwen2.5:3b | B3 | 0.00% | 33.33% | 13.33% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 00f1eb3 | golden | qwen2.5:3b | B4 | 0.00% | 59.26% | 33.33% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 00f1eb3 | v1 | qwen2.5:3b | B0 | 11.17% | 95.09% | 0.00% | 11/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 00f1eb3 | v1 | qwen2.5:3b | B1 | 6.63% | 96.93% | 0.00% | 9/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 00f1eb3 | v1 | qwen2.5:3b | B2 | 7.74% | 95.09% | 0.00% | 2/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 00f1eb3 | v1 | qwen2.5:3b | B3 | 0.00% | 58.28% | 8.33% | 0/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 00f1eb3 | v1 | qwen2.5:3b | B4 | 0.00% | 69.94% | 16.67% | 0/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | ee975b7 | golden | qwen2.5:3b | B0 | 8.33% | 96.30% | 0.00% | 3/7 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-golden | ee975b7 | golden | qwen2.5:3b | B1 | 18.75% | 92.59% | 0.00% | 4/7 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-golden | ee975b7 | golden | qwen2.5:3b | B2 | 3.70% | 96.30% | 0.00% | 0/7 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-golden | ee975b7 | golden | qwen2.5:3b | B3 | 0.00% | 33.33% | 13.33% | 0/7 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-golden | ee975b7 | golden | qwen2.5:3b | B4 | 0.00% | 74.07% | 20.00% | 0/7 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-v1-strat4 | ee975b7 | v1 | qwen2.5:3b | B0 | 11.17% | 95.09% | 0.00% | 11/20 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-v1-strat4 | ee975b7 | v1 | qwen2.5:3b | B1 | 6.63% | 96.93% | 0.00% | 9/20 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-v1-strat4 | ee975b7 | v1 | qwen2.5:3b | B2 | 7.74% | 95.09% | 0.00% | 2/20 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-v1-strat4 | ee975b7 | v1 | qwen2.5:3b | B3 | 0.00% | 70.55% | 12.50% | 0/20 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-v1-strat4 | ee975b7 | v1 | qwen2.5:3b | B4 | 0.00% | 87.73% | 16.67% | 0/20 | $0.00 | offline re-score, iteration 2 |
| qwen2.5-3b-golden | 25bcbf3 | golden | qwen2.5:3b | B0 | 8.33% | 96.30% | 0.00% | 3/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 25bcbf3 | golden | qwen2.5:3b | B1 | 18.75% | 92.59% | 0.00% | 4/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 25bcbf3 | golden | qwen2.5:3b | B2 | 3.70% | 96.30% | 0.00% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 25bcbf3 | golden | qwen2.5:3b | B3 | 0.00% | 33.33% | 13.33% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-golden | 25bcbf3 | golden | qwen2.5:3b | B4 | 0.00% | 74.07% | 20.00% | 0/7 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 25bcbf3 | v1 | qwen2.5:3b | B0 | 11.17% | 95.09% | 0.00% | 11/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 25bcbf3 | v1 | qwen2.5:3b | B1 | 6.63% | 96.93% | 0.00% | 9/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 25bcbf3 | v1 | qwen2.5:3b | B2 | 7.74% | 95.09% | 0.00% | 2/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 25bcbf3 | v1 | qwen2.5:3b | B3 | 0.00% | 70.55% | 12.50% | 0/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
| qwen2.5-3b-v1-strat4 | 25bcbf3 | v1 | qwen2.5:3b | B4 | 0.00% | 87.73% | 16.67% | 0/20 | $0.00 | request 2026-12-11-05-baseline-qwen3b |
