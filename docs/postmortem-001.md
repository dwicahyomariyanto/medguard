# Postmortem 001: LLM provider outage (simulated)

**This incident was simulated on 2026-12-11** by pointing the service at an unreachable model endpoint. It did not affect users. It is written in the same format as a real postmortem.

## Summary

With the provider unreachable, every summary request waited **14.0 s** before failing. The failure itself was safe: no medication list was produced, the response said "Summary unavailable", and the audit log recorded the error. The wait was not acceptable for clinicians and would have tied up instances under load.

## Timeline (simulation)

| Step | Observation |
| --- | --- |
| Model endpoint set to `http://127.0.0.1:9/v1` | — |
| `POST /v1/summaries` (golden case G01) | 200 after 14.0 s, `claims: []`, `error: "ConnectError: [Errno 111] Connection refused"` |
| Audit log | `summary_created` with `verdicts: {supported: 0, blocked: 0, escalate: 0}` and the error |

## Root cause

`_post_with_retry` made 4 attempts with 2 s, 4 s and 8 s back-off (14 s total) before giving up. Retrying is right for short rate limits (429) but wrong when the provider is down.

## What went well

- Fail-closed design held: no unverified medication list reached the response.
- The error was visible in the audit log and in structured logs.

## Actions

| Action | Status |
| --- | --- |
| Bound the retry budget: 3 attempts, 1 s then 2 s; configurable via `MEDGUARD_LLM_ATTEMPTS`, `MEDGUARD_LLM_BACKOFF_S` | Done (`_post_with_retry` in `src/medguard/llm.py`). Re-measured: fails closed after **3.0 s** |
| Circuit breaker: after N consecutive failures, fail immediately for 30 s | Open |
| Fallback model (local open-weight model) selected automatically when the breaker is open | Open |
| Alert when the summary error rate is above 5% for 5 minutes | Open (runbook threshold defined) |
