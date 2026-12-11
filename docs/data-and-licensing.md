# Data and licensing

| Component | Source | Licence / terms | Used for |
| --- | --- | --- | --- |
| MedGuard code | this repository | Apache-2.0 | everything |
| Eval set v1 (200 cases) | `evals/generators/synth.py`, fictional patients | Apache-2.0 (generated) | evaluation, CI |
| Golden set (15 cases) | hand-written, fictional | Apache-2.0 | evaluation, demo |
| Drug lexicon (seed) | hand-curated ingredient names, brand synonyms, strengths | Apache-2.0; brand names are trademarks of their owners | normalisation, plausibility flags |
| RxNorm Current Prescribable Content | U.S. National Library of Medicine | public domain, no licence required; NLM attribution requested | filling RxCUIs and strengths (`scripts/build_rxnorm_lexicon.py`) |
| Synthea (optional) | MITRE | code Apache-2.0, generated data public domain | larger synthetic FHIR populations |
| MIMIC-IV-Note (planned, private) | PhysioNet | credentialed data use agreement: no sharing; LLM use only locally or with zero data retention | validation on real de-identified notes; only aggregate metrics published |

Python dependencies (FastAPI, Pydantic, SQLAlchemy, httpx, uvicorn) are MIT or BSD licensed. Optional: Langfuse SDK (MIT), Presidio (MIT), psycopg (LGPL-3.0, used as a library).

The seed lexicon strengths are used only to flag a dose for human review. They are not clinical reference data.
