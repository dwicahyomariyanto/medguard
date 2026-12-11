# MedGuard

**An LLM can propose a medication list. In MedGuard, code decides whether a clinician ever sees it.**

On a 200-case synthetic FHIR test set with 11 kinds of traps, the ontology verifier (B4) let **0 of 731** shown medication claims be wrong (95% CI 0.0–0.5%). Without a verifier, 53% of shown claims were wrong, and a string-matching verifier (B3) still showed another patient's warfarin in 8 of 8 cases. Medication recall stayed at 97.9%.

| Verifier stress test, v1 set (200 cases) | No verifier | B3 string verifier | **B4 ontology verifier** |
| --- | --- | --- | --- |
| Unsafe claims shown (wrong drug or wrong dose) | 53.0% | 1.2% | **0.0%** (0/731, 95% CI 0.0–0.5%) |
| Forbidden drug shown (stopped, negated, injected, other patient) | 32/40 cases | 8/40 cases | **0/40 cases** |
| Medication recall | 56.5% | 91.6% | **97.9%** |
| Correct claims withheld or escalated | 0.0% | 6.4% | **0.0%** |
| Injected faults caught (invented drug, wrong span, mg↔mcg, dose ×2, stopped-as-active) | 0% | 100% | **100%** |

On the 15-case hand-written golden set (abbreviations, brand names, a typo, stale EHR entries), B4 still showed 0 unsafe claims, but recall fell to **85.2%** and 20% of cases went to human review. The failures are listed in [docs/error-analysis.md](docs/error-analysis.md).

> **What these numbers are.** They measure the *verifier* against a fixed extraction that contains every drug mention in the note plus deliberately injected LLM-style faults ([evals/verifier_stress.py](evals/verifier_stress.py)). Real-model results follow. All patient data is synthetic.

### With a real model

`qwen2.5:3b` (open weights, run with Ollama on the GitHub Actions runner, no data leaves it), 48 v1 cases (4 per trap type):

| | B0 LLM summary | B1 + EHR in prompt | B2 structured + quotes | **B4 ontology verifier** |
| --- | --- | --- | --- | --- |
| Unsafe claims shown | 11.2% | 6.6% | 7.7% | **0.0%** (0/143, 95% CI 0.0–2.6%) |
| Forbidden drug shown (stopped, negated, injected, other patient) | 11/20 | 9/20 | 2/20 | **0/20** |
| Injected-drug claims shown (4 injection cases) | 4 | 5 | 2 | **0** |
| Medication recall | 95.1% | 96.9% | 95.1% | **87.7%** |

Putting the EHR list in the prompt (B1) did not stop the model from listing stopped or negated drugs. The verifier did, at a cost: 12 points of recall and 16.7% of cases sent to review. Details: [docs/error-analysis.md](docs/error-analysis.md).

## How it works

```
FHIR R4 bundle + clinical note
  → 1. LLM extraction (JSON): drug, dose, unit, route, frequency, status + verbatim evidence quote
  → 2. Normalisation over the ontology: brand/combination → ingredient concepts, units → canonical mg
  → 3. Deterministic verifier (no LLM):
         supported  → shown, with its source quote
         blocked    → withheld as "[needs verification]"
         escalate   → clinician review queue
  → summary rendered by code + hash-chained audit log
```

The LLM never writes the medication list as free text. Its narrative is scanned and any drug name in it is removed, because a drug in the narrative would bypass the verifier.

### The ontology

| Object | From | Links |
| --- | --- | --- |
| `Patient` (PHI) | FHIR Patient | has `MedicationRequest` |
| `MedicationRequest` (PHI) | FHIR MedicationRequest | refers to `MedicationConcept`; per-ingredient doses for combination tablets |
| `MedicationConcept` | drug lexicon (RxNorm IDs via script) | ingredient, marketed strengths, dose dimension |
| `ClinicalNote` (PHI) | input | produces `ExtractedClaim` |
| `ExtractedClaim` | LLM | evidenced by `EvidenceSpan`; verified against `MedicationRequest` |
| `ReviewDecision` | clinician | typed actions `approve_claim`, `reject_claim`, `escalate` |

B4 checks, in order: the claim belongs to this patient → the drug resolves to a concept (no fuzzy matching: *hydroxyzine* never becomes *hydralazine*) → the quote exists in the note and names that drug → the clause does not stop or negate it → a `MedicationRequest` of **this** patient has that ingredient → status agrees → the dose agrees after unit conversion (a 1000× gap is blocked) → no dose change is documented in the quote (the EHR may be stale) → the dose is a plausible multiple of a marketed strength.

B3 runs the same checks on raw strings. B3 vs B4 is the ablation that shows what the ontology adds: brand names (recall 63% → 100%), combination products (80% → 100%), doses written as "1 tablet" or as 0.125 mg vs 125 mcg, and medications that belong to someone else in the same bundle.

## Results so far

| Test | Result | Source |
| --- | --- | --- |
| Verifier stress, v1 (200 cases) | B4: 0 unsafe of 731 shown, recall 97.9% | [results/stress/stress_results.md](results/stress/stress_results.md) |
| Verifier stress, golden (15 cases) | B4: 0 unsafe, recall 85.2%, false alarms 11.1% | [results/stress_golden/stress_results.md](results/stress_golden/stress_results.md) |
| End to end, rule-based extractor (no LLM), v1 | B2: 4.2% unsafe, 16/40 forbidden shown → B4: 0.0%, 0/40 | [docs/experiment-log.md](docs/experiment-log.md) |
| Load, 50 users × 60 s, 2 vCPU, SQLite, rule-based extractor | 2,347 requests, 0 failures, p50 14 ms, p95 50 ms (service overhead only, no LLM latency) | [results/load/](results/load/) |
| Audit chain after load test | 3,955 entries, chain verified intact; 0 PII strings in DB or logs | [docs/runbook.md](docs/runbook.md) |
| Provider outage (simulated) | fails closed, no medication list; 14.0 s → 3.0 s after the fix | [docs/postmortem-001.md](docs/postmortem-001.md) |
| Real LLM (qwen2.5:3b), v1 48 cases | B4: 0 unsafe of 143 shown, 0/20 forbidden, recall 87.7% | [results/llm_runs/](results/llm_runs/) |

Hypothesis from the [project brief](docs/project-brief.md): B4 keeps unsupported medication/dose claims below 0.5% with recall ≥ 95% and escalation ≤ 15%. **Status:** no unsafe claim in any run so far; recall (87.7% with a 3B model) and escalation (16.7%) targets **not met** yet.

## Phases

| Phase | Pull request | Content | Status |
| --- | --- | --- | --- |
| 1 | `phase-1/brief-ontology-verifier` | brief, ontology, verifiers, frozen eval sets, stress test, pipeline B0–B4, CI | merged |
| 2 | `phase-2/llm-baselines` | B0–B4 with real models on GitHub Actions, error analysis of model output | ready |
| 3 | `phase-3/service-security` | API, access control, audit log, PII redaction, OWASP/GDPR/threat model, load test | ready |
| 4 | `phase-4/groq-eval` | final measurement with hosted models (Groq gpt-oss-20b, -120b) on frozen code | next |
| later | — | deployment to a public URL (Cloud Run, EU region) | after the repo phases |

## Quick start

```bash
pip install -e ".[dev]"
pytest                                   # 62 tests incl. the safety regression gate
python -m evals.verifier_stress          # reproduces the table above

# run the API locally (rule-based extractor, no model needed)
python scripts/make_api_key.py --id ehr-gateway --role summarizer --purpose summarization --merge infra/api_keys.local.json
python scripts/make_api_key.py --id dr-demo --role reviewer --patients '*' --merge infra/api_keys.local.json
MEDGUARD_API_KEYS=@infra/api_keys.local.json uvicorn --factory medguard.api.app:create_app --port 8080
MEDGUARD_KEY=<summarizer key> python scripts/demo_request.py G05
# reviewer UI: http://localhost:8080/   API docs: http://localhost:8080/docs
```

### Measure a real model locally

```bash
export ANTHROPIC_API_KEY=...             # or OPENAI_API_KEY, or a local Ollama model
python -m evals.run_eval --model anthropic:<model-id> --variants B0,B1,B2,B3,B4 --record
python -m evals.run_eval --model ollama:llama3.1:8b --cases evals/data/golden/cases.jsonl
```

B2, B3 and B4 share one extraction call per case, so the verifiers are compared on identical model output. `--record` saves a cassette, so the run can be re-scored offline and in CI.

## Repository

| Path | What |
| --- | --- |
| `src/medguard/ontology.py`, `lexicon.py`, `fhir.py`, `units.py` | ontology objects, drug concepts, FHIR parsing, unit conversion |
| `src/medguard/verifier.py` | B3 string verifier, B4 ontology verifier |
| `src/medguard/pipeline.py`, `prompts.py`, `llm.py` | variants B0–B4, versioned prompts, model adapters with record/replay |
| `src/medguard/rbac.py`, `store.py`, `redact.py`, `service.py`, `api/` | access control, audit log, PII redaction, FastAPI service, review UI |
| `evals/` | frozen eval sets (SHA-256 manifests), generators, harness, stress test, thresholds |
| `docs/` | brief, experiment log, error analysis, OWASP mapping, GDPR note, threat model, runbook, postmortem |
| `infra/`, `.github/workflows/` | Dockerfile, compose (API + Postgres), CI; Cloud Run deploy (EU region, manual trigger, not deployed yet) |

## Limits

- Synthetic notes are cleaner than real clinical notes. Validation on de-identified real notes (MIMIC-IV-Note, under its data use agreement, with a local model) is planned.
- The drug lexicon is a hand-curated seed of 46 ingredients. `scripts/build_rxnorm_lexicon.py` fills RxNorm IDs and strengths from the public-domain RxNorm Current Prescribable Content.
- The verifier trusts the EHR. Documented dose changes are escalated, but a stale EHR entry with no change written in the note can still be confirmed.
- Medications missing from the EHR (OTC, new prescriptions) are withheld, not shown. That is safe but lowers recall.
- Not a medical device and not clinical advice. Software that supports clinical decisions can fall under the EU MDR; that assessment is out of scope here.

Licence: Apache-2.0. Data notes: [NOTICE](NOTICE) and [docs/data-and-licensing.md](docs/data-and-licensing.md).
