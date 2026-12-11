# Contributing

1. Branch from `main` (`feat/...`, `fix/...`, `docs/...`), open a pull request, merge only with green CI.
2. CI must pass: `ruff`, `mypy`, `pytest` (includes the safety gate in `tests/test_eval_regression.py`), `pip-audit`, gitleaks, Trivy.
3. **Eval sets are frozen.** Never edit `evals/data/*/cases.jsonl` in place. A new version goes in a new folder (`v2/`) with its own `MANIFEST.json`, and results on the old version stay comparable.
4. **Thresholds change only with a reason.** Edit `evals/thresholds.json` and add a dated entry to its `_rationale` saying what changed and what it costs.
5. Changing the model, a prompt or the verifier: run `python -m evals.run_eval` on v1 and golden, keep the cassette (`--record`), and let the tool append rows to `docs/experiment-log.md`.
6. No real patient data in the repository, in issues or in test fixtures.
