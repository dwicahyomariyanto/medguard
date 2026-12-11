# Evaluation requests

Each JSON file here is one evaluation request. Pushing a new or changed request to a `phase-*` branch
runs it on GitHub Actions (`.github/workflows/llm-eval.yml`), and the workflow commits the results to
`results/llm_runs/<request name>/` on the same branch.

- `"auth": "github_token"`: GitHub Models, called with the workflow's own token. No setup needed;
  free usage has daily request limits, so large runs are split over several requests.
- Any other OpenAI-compatible provider (e.g. Groq): set `base_url` and add the key as the repository
  secret `LLM_API_KEY`.

Requests are never edited after they ran: a follow-up is a new file with the next number. Responses
are cached in a cassette per run, so a request that stopped on a rate limit can be re-run with a new
file that reuses the same `label`, and only the missing calls reach the model.
