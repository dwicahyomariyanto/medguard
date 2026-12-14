# Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D1 | Models and provider for the LLM evaluation | Decided 2026-12-11 |
| D2 | Repository first, deployment later | Decided 2026-12-11 (maintainer) |
| D3 | Synthetic patient data only in the repository | Decided 2026-12-11 |
| D4 | Hosting: Fly.io (service and public demo) | Decided 2026-12-11, HF Space retired 2026-12-12, Fly.io switched off 2026-12-14 (maintainer) |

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

## D4: Hosting

**Decision:** the full service (API, review UI, demo) runs on Fly.io in `fra` (Frankfurt): https://medguard-dwicahyomariyanto.fly.dev, live since 2026-12-12. The Hugging Face static Space was retired the same day: one public address, and the demo's checks run live on the server instead of being computed at build time.

| Option | For | Against | Outcome |
| --- | --- | --- | --- |
| Hugging Face Docker Space | free until late 2026 | now needs PRO on free CPU (HTTP 402, 2026-12-11) | Replaced by a static Space (demo only), retired 2026-12-12 |
| Fly.io | runs the existing Docker image unchanged; EU region; a volume keeps the audit log; machines stop when idle; Free plan covers $5 of usage a month | needs a Fly account | **Chosen** for the service |
| Cloud Run | EU region, scales to zero, Secret Manager | GCP project, Workload Identity setup, billing account | Workflow kept, manual |

Sizing: one `shared-cpu-1x` machine with 512 MB, stopped when idle, and a 1 GB volume for SQLite. One machine is required while the database is SQLite on a volume; moving to Postgres (already supported through `DATABASE_URL`) lifts that. The image runs as root only long enough to give the volume to uid 10001, then drops all privileges (`infra/docker-entrypoint.sh`); CI checks this on every push.

**Update 2026-12-14:** the maintainer no longer needs a hosted copy. The automatic deploy (`deploy-fly.yml`) was removed and the Fly.io app is deleted by the maintainer. `fly.toml` and the entrypoint stay, so `fly deploy` brings the service back unchanged.
