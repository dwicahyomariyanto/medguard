# OWASP Top 10 for LLM Applications (2025): mapping and evidence

Each risk has a control and a check that runs in CI (`pytest`) or a measured result.

| Risk | How it shows up here | Control | Target | Evidence |
| --- | --- | --- | --- | --- |
| LLM01 Prompt injection | Instructions hidden in the note or in a pasted portal message | Note wrapped as data in the prompt; verifier cannot be overridden by text: an injected drug has no `MedicationRequest` | 0 injected drugs shown | stress v1 `injection` 8/8 cases and golden G06: 0 shown; `test_injection_obeying_model_is_contained` assumes the model fully obeys the injection |
| LLM02 Sensitive information disclosure | PII in logs, traces, stored claims, summaries | Regex + known-name redaction before any log, trace (Langfuse `mask`), stored evidence or summary; patient ids stored as keyed HMAC pseudonyms; raw note never stored | 0 PII strings in DB or logs | `test_no_raw_pii_persisted_or_logged`; after the load test: 0 hits over 2,290 summaries |
| LLM03 Supply chain | Vulnerable dependencies, poisoned image | pinned build, `pip-audit`, Trivy image scan (fails on HIGH/CRITICAL), CycloneDX SBOM per build, gitleaks | 0 HIGH/CRITICAL unfixed | `.github/workflows/ci.yml` |
| LLM04 Data and model poisoning | Eval set or lexicon silently changed | Eval sets frozen with SHA-256 manifests; lexicon changes only through reviewed PRs with a generated report | load fails if a hash differs | `test_eval_sets_are_frozen` |
| LLM05 Improper output handling | Model output used as data or HTML | Output parsed against a schema; any parse failure → fail closed (no medication list); UI renders with `textContent`, never `innerHTML` | 100% of outputs validated | `test_malformed_model_output_fails_closed` |
| LLM06 Excessive agency | Model writes to the EHR | No write tools; the FHIR client only reads (GET), one patient at a time, on the configured server; only reviewers act, through typed actions | no write endpoint to the EHR | API surface in `api/app.py`; `fhir_client.py` (`upload` is used only by test loaders) |
| LLM07 System prompt leakage | Prompt reveals secrets | Prompts contain no secrets or keys; prompts are versioned and hashed in every run | no secrets in prompts | `prompts.py` |
| LLM08 Vector / embedding weaknesses | n/a: no retrieval in v0.1 | — | — | planned with RAG over guidelines |
| LLM09 Misinformation | Invented drug or dose in a clinical summary | Ontology verifier + human review; narrative stripped of drug names | unsafe claim rate < 0.5% | stress v1: 0/731 (95% CI 0.0–0.5%) |
| LLM10 Unbounded consumption | Request floods, huge notes, cost spikes | API keys, per-principal token bucket, 1 MB body / 20,000-char note limits, `max_tokens`, bounded retries | 429 / 413 enforced | `test_rate_limit`, `test_oversized_note_rejected` |
