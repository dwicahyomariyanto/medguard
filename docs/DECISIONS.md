# Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D1 | Models and provider for the LLM evaluation | Decided 2026-12-11 |
| D2 | Repository first, deployment later | Decided 2026-12-11 (maintainer) |
| D3 | Synthetic patient data only in the repository | Decided 2026-12-11 |

## D1: Models and provider

**Decision:** open-weight models served by Ollama on the GitHub Actions runner, starting with `qwen2.5:3b`. No key is needed and no data leaves the runner. Larger or hosted models can be added later through `LLM_API_KEY` (e.g. Groq `openai/gpt-oss-20b`, as in the previous project).

| Option | For | Against | Outcome |
| --- | --- | --- | --- |
| GitHub Models (workflow token) | no key to manage | — | **Not usable here**: on 2026-12-11 both `models.github.ai/inference/chat/completions` and `/catalog/models` answered `HTTP 200 text/plain "OK"` to an authenticated request from this repository (requests 02, 03 and a curl diagnostic) |
| Ollama on the runner | no key; data stays on the runner (GDPR story); open weights | CPU only, so small models and slow runs (tens of seconds per call) | **Chosen** for the first baselines |
| Groq via `LLM_API_KEY` | fast; larger open-weight models (`gpt-oss-20b/120b`, Apache-2.0) | needs the repository secret | Optional next step |

The runner supports all three; switching is a new request file, not a code change. Responses are cached in cassettes, so every number can be re-scored offline and a stopped run resumes where it stopped.

## D2: Repository first, deployment later

All phases are delivered as pull requests with measured results. The Dockerfile and a manual-only Cloud Run workflow exist, but nothing is deployed until the repository phases are done.

## D3: Synthetic data only

The repository holds only fictional patients (generated v1 set, hand-written golden set). Real de-identified notes (MIMIC-IV-Note) would need credentialed PhysioNet access, a data use agreement that forbids sharing, and a local model or zero-retention provider; only aggregate metrics could be published.
