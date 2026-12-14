# Runbook

## Health checks

| Check | Command | Healthy |
| --- | --- | --- |
| Liveness | `curl $URL/health` | `{"status":"ok", ...}` with the expected variant and model |
| Auth wall | `curl -s -o /dev/null -w '%{http_code}' $URL/v1/reviews` | `401` |
| Audit integrity | `curl -H "x-api-key: $AUDITOR_KEY" $URL/v1/audit/verify` | `{"chain_ok": true, "first_bad_seq": null}` |
| Error rate | Logs: `msg=summary_created` with `error != null` | < 1% of summaries over 15 min |
| Escalation rate | Logs: `verdicts.escalate > 0` share | within ±10 points of the last eval run; a jump means the model or the input changed |

## Incidents

**LLM provider down or slow.** Symptom: `summary_created` events with `error: ConnectError` / `HTTPStatusError`; responses say "Summary unavailable". The service fails closed: no medication list is shown. Action: check the provider status page; switch `MEDGUARD_MODEL` to the fallback model (e.g. a local `ollama:` model) and redeploy; tell clinical users that summaries are paused. Retry budget: `MEDGUARD_LLM_ATTEMPTS` (default 3), `MEDGUARD_LLM_BACKOFF_S` (default 1).

**Audit chain broken (`chain_ok: false`).** Treat as a security incident. Freeze writes (scale to 0), snapshot the database, find `first_bad_seq`, compare with backups, inform the security officer. Do not "repair" the chain in place.

**Sudden rise in blocked claims.** Usually an EHR format change (new display names → `not_in_record`) or a prompt/model change. Compare `verdict_reasons` with the last eval run; run `python -m evals.run_eval --replay <cassette>` to rule out code regressions.

**Suspected PII in logs.** Stop log export, rotate the affected log sink, add the pattern to `redact.py` with a test, and follow the DPO's breach procedure (72-hour clock under Art. 33 GDPR).

## Routine operations

| Task | How |
| --- | --- |
| Add an API key | `python scripts/make_api_key.py --id <name> --role <role> --merge <keys.json>`; put the JSON in the repository secret `MEDGUARD_API_KEYS` (Fly.io) or the Secret Manager secret (Cloud Run); redeploy |
| Revoke a key | Remove its hash from the secret; redeploy |
| Rotate the pseudonym key | Not in place: it changes every patient reference. Plan a migration with the DPO |
| Update the drug lexicon | `python scripts/build_rxnorm_lexicon.py --zip <release.zip>`, review the generated report, open a PR; CI re-runs the safety gate |
| Change the model or prompt | Run `evals.run_eval` on v1 and golden with `--record`, add rows to the experiment log, open a PR |

## Fly.io (switched off 2026-12-14)

No app runs on Fly.io now. To bring it back: `fly launch --no-deploy --copy-config` (or `fly apps create`), then `fly deploy --ha=false`.

| Task | How |
| --- | --- |
| Deploy | By hand: `fly deploy --ha=false` (the automatic workflow was removed) |
| Logs | `fly logs --app <FLY_APP>` |
| Roll back | `fly releases --app <FLY_APP>`, then `fly deploy --image <previous image>`; or revert the PR on `main` |
| Verify the audit chain | `GET /v1/audit/verify` with an auditor key |
| Back up the database | `fly ssh sftp get /data/medguard.db --app <FLY_APP>` (holds pseudonymised data only) |
| Cost | idle machine is stopped (`auto_stop_machines`); volume 1 GB. Check the Fly dashboard's billing page |
