# Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D1 | Models and provider for the LLM evaluation | Decided 2026-12-11 |
| D2 | Repository first, deployment later | Decided 2026-12-11 (maintainer) |
| D3 | Synthetic patient data only in the repository | Decided 2026-12-11 |

## D1: Models and provider

**Decision:** GitHub Models, called from GitHub Actions with the workflow's own `GITHUB_TOKEN` (`models: read`). Start with `openai/gpt-4.1-mini`; add a second model family once the smoke test passes, so results do not depend on one vendor.

| Option | For | Against |
| --- | --- | --- |
| GitHub Models (workflow token) | No key to create or store; runs where the code runs; free tier | Daily request limits on the free tier; long runs must be split into several requests |
| Groq (`openai/gpt-oss-20b`, `-120b`, key as `LLM_API_KEY`) | Used in the previous project; fast; Apache-2.0 open-weight models | Needs a repository secret |
| Local open-weight model (Ollama) | Data never leaves the machine (strong GDPR story) | Needs a GPU; slow on CI runners |

The runner supports all three; switching is a new request file, not a code change. Responses are cached in cassettes, so every number can be re-scored offline and a rate-limited run resumes where it stopped.

## D2: Repository first, deployment later

All phases are delivered as pull requests with measured results. The Dockerfile and a manual-only Cloud Run workflow exist, but nothing is deployed until the repository phases are done.

## D3: Synthetic data only

The repository holds only fictional patients (generated v1 set, hand-written golden set). Real de-identified notes (MIMIC-IV-Note) would need credentialed PhysioNet access, a data use agreement that forbids sharing, and a local model or zero-retention provider; only aggregate metrics could be published.
