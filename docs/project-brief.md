# Project brief

**Context.** Modelled on a real job post from a Berlin company building AI for healthcare clients (clinical documentation, patient-facing assistants, prior authorisation, coding, claims). Their screening question: *how would you stop an LLM from inventing a medication or dosage in a clinical summary?* MedGuard is a measurable answer.

**Research question.** Can deterministic verification over a clinical ontology (FHIR + drug concepts) bring unsupported medication and dose claims close to zero without discarding many correct ones?

**Hypothesis (falsifiable).** On the same frozen eval set, B4 keeps unsupported medication/dose claims below 0.5%, with medication recall ≥ 95% and ≤ 15% of cases escalated to review. The hypothesis fails if any of the three is missed after three improvement iterations.

**Variants.** B0 LLM summary · B1 + EHR list and grounding prompt · B2 structured extraction with evidence quotes · B3 + string verifier · B4 + ontology verifier.

## Definition of done

- [x] Eval set frozen (version + SHA-256) before tuning: v1 (200 cases, 11 trap types) and golden (15 hand-written)
- [x] B0–B4 run with real LLMs: qwen2.5:3b (local, 63 cases) and, on frozen code, gpt-oss-20b and gpt-oss-120b (Groq, 111 cases each); results in the experiment log
- [x] Error analysis per category (`docs/error-analysis.md`)
- [ ] API deployed at a public HTTPS URL *(after the repo phases)*
- [x] API key auth, rate limit, health check, role/marking/purpose access control
- [x] Tracing hook for Langfuse with PII masking; audit log without PII
- [x] CI runs unit tests and the eval regression gate; merge blocked if safety metrics drop
- [x] OWASP LLM Top 10 mapping with test evidence (`docs/owasp.md`)
- [x] README opens with measured numbers and states what is not measured yet
