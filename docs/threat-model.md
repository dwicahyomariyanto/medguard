# Threat model (STRIDE)

Assets: patient data in requests, summaries and claims, the audit log, API keys, the pseudonym key, the LLM provider key.
Trust boundaries: EHR gateway → API; API → LLM provider; API → database; reviewer browser → API.

| Threat | Example | Mitigation | Test or evidence |
| --- | --- | --- | --- |
| **S**poofing | Stolen or guessed API key | 256-bit random keys, stored only as SHA-256 hashes, constant-time comparison, per-key rate limit | `test_auth_required`, `test_rate_limit` |
| **T**ampering | Editing an audit entry to hide a decision | Hash chain over every entry; Postgres advisory lock keeps one chain across instances; `/v1/audit/verify` | `test_audit_chain_detects_tampering` |
| **T**ampering | Prompt injection in the note | Verifier is independent of model output; claims need a record in the EHR | `test_injection_obeying_model_is_contained` |
| **R**epudiation | A reviewer denies rejecting a claim | Every decision is audited with actor, role, time and comment | `test_summary_review_and_audit_flow` |
| **I**nformation disclosure | PHI in logs, traces, error messages | Redaction before logging and tracing; generic 403/404 bodies; no raw notes stored | `test_no_raw_pii_persisted_or_logged` |
| **I**nformation disclosure | Reviewer reads another clinic's patients | Assignment check by pseudonym for queue and decisions | `test_summary_review_and_audit_flow` (other reviewer gets an empty queue and 403) |
| **I**nformation disclosure | A crafted patient id or a paging link makes the service read other data from the EHR or call another host (SSRF) | FHIR server address only from configuration; patient id must match the FHIR id grammar; `next` links followed only on the same origin; https required outside localhost; access checked before any EHR read | `test_patient_id_cannot_change_the_request`, `test_paging_link_to_another_host_is_refused`, `test_access_checked_before_the_ehr_is_read` |
| **D**enial of service | Floods, huge payloads, slow provider | Token bucket, body and note size limits, bounded retries (~3 s), Cloud Run max instances | `test_oversized_note_rejected`; postmortem-001 |
| **E**levation of privilege | Engineer triggers summaries or reads PHI | Deny-by-default policy matrix | `test_policy_matrix` (12 cases) |

Residual risks: the in-memory rate limiter is per instance (use Redis with more than one instance); the regex redactor can miss unusual identifiers (enable Presidio for production); `--allow-unauthenticated` on Cloud Run relies on API-key auth in the app (put an API gateway or IAP in front for production).
