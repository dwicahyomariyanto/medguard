# GDPR design note

Design note for a deployment with EU healthcare data. It is not legal advice; a controller's DPO decides.

**Data categories.** Clinical notes and FHIR resources are health data, a special category under Art. 9 GDPR. This repository contains only synthetic, fictional data.

**Roles.** The healthcare provider is the controller; the operator of MedGuard is a processor under an Art. 28 agreement. The LLM provider is a sub-processor unless a local model is used.

| Principle | Design decision |
| --- | --- |
| Data minimisation | Only `Patient`, `MedicationRequest` and `Condition` are read, and from the EHR only for the one patient asked for (`FhirClient.patient_bundle`; other patients' resources are dropped even if the server returns them). The note is processed in memory and never stored. |
| Pseudonymisation (Art. 4(5), 32) | Patient ids stored as HMAC-SHA256 with a key held in Secret Manager. Evidence quotes are redacted before storage. |
| Purpose limitation | Every request carries a purpose; only `summarization` is accepted, and only for principals granted that purpose (`rbac.py`). |
| Storage limitation | Summaries and claims: proposed 90 days. Audit log: proposed 6 years (hashes, ids and reasons only, no PHI). Values for the controller to confirm. |
| Integrity and confidentiality | TLS, encryption at rest (managed Postgres), role/marking/purpose access control, hash-chained audit log, secrets only in Secret Manager. |
| Data residency | Cloud Run and Cloud SQL in `europe-west3` (Frankfurt). |
| LLM provider | Use a provider contract with zero data retention, no training on inputs and an EU processing option, or run an open-weight model locally (`ollama:` / `openai-compat:` adapters). |
| Data subject rights | Records are keyed by pseudonym; the controller can resolve a pseudonym with the key to answer access or erasure requests. Audit entries keep the pseudonym only. |
| DPIA (Art. 35) | Large-scale processing of health data with new technology: a DPIA is expected before production use. |

**Medical device regulation.** Software that informs clinical decisions can qualify as a medical device under EU MDR (Regulation 2017/745). MedGuard summarises documented facts and does not recommend treatment, but the classification is the manufacturer's decision and is out of scope here.
