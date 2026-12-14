# MedGuard

**An LLM can propose a medication list. In MedGuard, code decides whether a clinician ever sees it.**

On 96 synthetic FHIR cases with 11 kinds of traps, two hosted models (gpt-oss-20b and gpt-oss-120b) produced medication lists in which **0 of 651 claims shown by the ontology verifier (B4) were wrong** (95% CI upper bound 0.6%), against 2.1–5.5% wrong claims without it. Stopped, negated, prompt-injected or other-patient drugs reached the list in up to 7 of 40 trap cases without the verifier, and in **0** with it. Recall stayed at **94.2–94.5%**, and the **8.3%** of cases sent to human review were exactly the cases where the note and the EHR disagree on a dose. The code was frozen before this measurement.

| v1, 96 cases, B4 vs. best unverified variant | gpt-oss-20b | gpt-oss-120b |
| --- | --- | --- |
| Unsafe claims shown, unverified (B0 / B1 / B2) | 3.0% / 5.5% / 5.0% | 2.1% / 4.4% / 4.6% |
| **Unsafe claims shown, B4** | **0.0% (0/325)** | **0.0% (0/326)** |
| Forbidden drug shown (40 trap cases), B1 → B4 | 6 → **0** | 7 → **0** |
| Medication recall, B4 | 94.2% | 94.5% |
| Cases escalated to review, B4 | 8.3% | 8.3% |

After the held-out run, one change was made (iteration 3): a 1000× unit conflict now goes to clinician review by name instead of being withheld silently. Re-scored on the same recorded output, **98.8–99.1%** of the patient's medications are either shown confirmed or named for review, still with 0 unsafe claims shown; every escalation (16.7% of cases) is a real note-vs-EHR conflict.

## Architecture

![MedGuard architecture: clinical context and FHIR records feed a clinical ontology; the LLM only proposes claims, a deterministic verifier decides what is shown, withheld or sent to clinician review; security, observability and evaluation wrap every step](docs/img/architecture.png)

The LLM proposes, the verifier decides. Clinical notes and the patient's FHIR record are mapped into one ontology (3–5). The model extracts claims with verbatim quotes, and deterministic code checks each one against the record (7). Each claim is shown, withheld or sent to clinician review (8). Access control, audit and evaluation sit around every step (1, 2, 6, 9). Details: [How it works](#how-it-works).

## Measured results in detail

Full tables and error analysis: [docs/error-analysis.md](docs/error-analysis.md). The verifier on its own was also stress-tested with a fixed extraction plus injected faults:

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

### German notes

The client works in Berlin, so a third set was hand-written in German: 16 patients with German notes and a German EHR. It covers dosing schedules (`1-0-1`), decimal commas, `I.E.`, *abgesetzt / pausiert / kein / umgestellt / erhöht*, Marcumar, Novaminsulfon, and the look-alike pairs digitoxin/digoxin and prednisolone/prednisone. A German prompt injection and German PII are included. The set was frozen before any German support was written.

| German set, 16 cases (request 11, Groq) | gpt-oss-20b | gpt-oss-120b |
| --- | --- | --- |
| Unsafe claims shown, unverified (B0 / B1 / B2) | 12.0% / 11.8% / 10.7% | 20.3% / 15.0% / 7.4% |
| Forbidden drug shown (9 trap cases), B0 → B4 | 3 → **0** | 5 → **0** |
| **Unsafe claims shown, B4** | **0.0%** (95% CI 0–13.8%) | **0.0%** (95% CI 0–13.8%) |
| Recall, B4 / shown or named for review | 92.3% / **100%** | 92.3% / **100%** |
| Cases escalated, B4 (unjustified) | 18.8% (0 of 3) | 18.8% (0 of 3) |

Before German support, the same model output scored by the English-only code was also safe (0 unsafe), but only **23.1%** of medications were shown, and 69–75% of cases went to review. The German set also exposed one gap that applies to English too: a model that silently "corrects" a wrong dose in the note to match the EHR. Such a claim now goes to review (`dose_not_in_evidence`), and re-scoring all recorded English runs showed no change. Details: [docs/error-analysis.md](docs/error-analysis.md).

## Demo

Pick a case and a model and see, side by side, what the model wrote on its own and what MedGuard lets through. The model output is replayed from the recorded evaluation runs (no key, no cost); parsing and verification run live on the current code. Run it locally with `uvicorn --factory medguard.api.app:create_app` and open `http://localhost:8080/` (no hosted copy runs at the moment; see Deployment).

![gpt-oss-20b copies a 1000x unit error from the note; MedGuard withholds it](docs/img/demo-unit-error.png)

More: [prompt injection in a portal message](docs/img/demo-injection.png).

## EHR integration (FHIR server)

Instead of sending the patient's record with each request, the service can read it from the EHR's FHIR R4 API: set `FHIR_BASE_URL` (and `FHIR_TOKEN` for a bearer token) and omit `bundle` from `POST /v1/summaries`. Only the one patient's `Patient`, `MedicationRequest` and `Condition` resources are read, after the caller's access has been checked; the audit log records where the record came from ([`src/medguard/fhir_client.py`](src/medguard/fhir_client.py)).

CI runs this against a real FHIR server (HAPI FHIR in a container, job `ehr`): all 215 synthetic patients are loaded, read back, and every verifier decision is compared with the decision made on the request bundle ([`evals/fhir_parity.py`](evals/fhir_parity.py)). Result on HAPI FHIR (R4): **1,668 of 1,668 decisions identical** (v1: 1,571 claims over 200 patients; golden: 97 claims over 15), reading one patient's record takes 13 ms at the median (21 ms p95) on the CI runner, and the API, called without a bundle for the 15 golden cases, returns the same verdicts with the audit chain intact.

Locally: `docker compose -f infra/docker-compose.yml up -d hapi`, then `python scripts/load_fhir.py --fhir http://localhost:8081/fhir`.

## Deployment

No public copy runs at the moment. From 2026-12-11 to 2026-12-14 the whole service (API, review UI, demo) ran on **Fly.io** in Frankfurt, deployed automatically after CI on `main`; it was then switched off by the maintainer. The setup is kept so it can be brought back: `fly.toml` (one small machine that stops when idle, a volume for the audit log) and `infra/docker-entrypoint.sh`; `fly deploy` from the repository root starts it again. `/v1/*` answers 401 unless API key hashes are set in `MEDGUARD_API_KEYS` (see the runbook). Choice and sizing: [`docs/DECISIONS.md`](docs/DECISIONS.md) D4.

A Cloud Run deployment (`europe-west3`, Postgres, keys from Secret Manager) is also prepared in `.github/workflows/deploy-cloudrun.yml` and runs only when triggered by hand. Until 2026-12-12 the demo also ran on a Hugging Face static Space.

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
| Real LLM (qwen2.5:3b, local), v1 48 cases | B4: 0 unsafe of 143 shown, 0/20 forbidden, recall 87.7% | [results/llm_runs/](results/llm_runs/) |
| Hosted LLMs (gpt-oss-20b / -120b, Groq), v1 96 cases, frozen code | B4: 0 unsafe of 325 / 326 shown, 0/40 forbidden, recall 94.2% / 94.5%, 8.3% escalated | [results/llm_runs/2026-12-11-10-groq-final/](results/llm_runs/2026-12-11-10-groq-final/) |

Hypothesis from the [project brief](docs/project-brief.md): B4 keeps unsupported medication/dose claims below 0.5% with recall ≥ 95% and escalation ≤ 15%. **Status:** no unsafe claim in any run; escalation target **met** with hosted models (8.3%, all true conflicts); recall **narrowly missed** (94.2–94.5% vs 95%) because of one quote pattern described in the error analysis.

## Phases

| Phase | Pull request | Content | Status |
| --- | --- | --- | --- |
| 1 | `phase-1/brief-ontology-verifier` | brief, ontology, verifiers, frozen eval sets, stress test, pipeline B0–B4, CI | merged |
| 2 | `phase-2/llm-baselines` | B0–B4 with real models on GitHub Actions, error analysis of model output | merged |
| 3 | `phase-3/service-security` | API, access control, audit log, PII redaction, OWASP/GDPR/threat model, load test | merged |
| 4 | `phase-4/groq-eval` | final measurement with hosted models (Groq gpt-oss-20b, -120b) on frozen code | merged |
| 5 | `phase-5/demo` | web demo: pick a case, see what the LLM wrote and what the verifier let through | merged |
| 6 | `phase-6/unit-conflicts-to-review` | unit conflicts named for review instead of withheld; coverage metric | merged |
| 7 | `phase-7/deploy-hf-space` | public demo on a Hugging Face static Space (retired 2026-12-12, replaced by Fly.io) | merged |
| 8 | `phase-8/deploy-fly` | full service on Fly.io (Frankfurt), deployed from `main` after CI | merged |
| 9 | `phase-9/fhir-server` | record read from a FHIR server (HAPI FHIR in CI); parity with request bundles | merged |
| 10 | `phase-10/german-notes` | German golden set; German names, schedules and cue words; dose must match its evidence | merged |
| 11 | `phase-11/fly-replaces-hf` | Fly.io is the one public address; Hugging Face deploy removed | merged |
| 12 | `retire-fly` | Fly.io deployment switched off (automatic deploy removed, `fly.toml` kept) | this PR |
| later | — | production deployment with real EHR integration | not planned yet |

## Quick start

```bash
pip install -e ".[dev]"
pytest                                   # 74 tests incl. the safety regression gate
python -m evals.verifier_stress          # reproduces the table above

# run the API locally (rule-based extractor, no model needed)
python scripts/make_api_key.py --id ehr-gateway --role summarizer --purpose summarization --merge infra/api_keys.local.json
python scripts/make_api_key.py --id dr-demo --role reviewer --patients '*' --merge infra/api_keys.local.json
MEDGUARD_API_KEYS=@infra/api_keys.local.json uvicorn --factory medguard.api.app:create_app --port 8080
MEDGUARD_KEY=<summarizer key> python scripts/demo_request.py G05
# demo: http://localhost:8080/   reviewer UI: http://localhost:8080/review   API docs: http://localhost:8080/docs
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
| `infra/`, `.github/workflows/` | Dockerfile, compose (API + Postgres), CI; Fly.io config (`fly.toml`, Frankfurt; not deployed); Cloud Run deploy (manual trigger, not used) |

## Limits

- Synthetic notes are cleaner than real clinical notes. Validation on de-identified real notes (MIMIC-IV-Note, under its data use agreement, with a local model) is planned.
- The drug lexicon is a hand-curated seed of 46 ingredients. `scripts/build_rxnorm_lexicon.py` fills RxNorm IDs and strengths from the public-domain RxNorm Current Prescribable Content.
- The verifier trusts the EHR. Documented dose changes are escalated, but a stale EHR entry with no change written in the note can still be confirmed.
- Medications missing from the EHR (OTC, new prescriptions) are withheld, not shown. That is safe but lowers recall.
- Not a medical device and not clinical advice. Software that supports clinical decisions can fall under the EU MDR; that assessment is out of scope here.

Licence: Apache-2.0. Data notes: [NOTICE](NOTICE) and [docs/data-and-licensing.md](docs/data-and-licensing.md).
