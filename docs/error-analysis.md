# Error analysis

Every claim that B4 did not handle correctly on the golden set, with its root cause and what was done. Source: `results/stress_golden/` and `results/runs/*golden*` (rule-based extractor, commit acc17b0).

## Golden set, B4, iteration 2

| Case | What happened | Root cause | Category | Action |
| --- | --- | --- | --- | --- |
| G07 | Amlodipine shown; note says the dose was increased today, EHR still has the old 5 mg | Verifier trusts the EHR; EHR is stale | verifier | **Fixed in iteration 2**: a dose whose evidence clause documents a change (increased, reduced, switched, "from X to Y") is escalated, never auto-confirmed |
| G08 | `Lantus 20 units` escalated though 20 units is correct | Same rule: "Reduce Lantus to 20 units" documents a change | verifier (intended) | Accepted: a clinician confirms dose changes. Costs recall |
| G13 | `Furosemide 40 mg` escalated though correct | "increased from daily last week" documents a change | verifier (intended) | Accepted, as G08 |
| G09 | `Metfromin 500 bid` not recognised | Typo; the lexicon does no fuzzy matching by design | normalisation | Open. Fuzzy matching is unsafe (*hydroxyzine* vs *hydralazine*). Option: suggest a correction to the reviewer, never auto-resolve |
| G11 | `occasional ibuprofen` withheld | OTC drug missing from the EHR → `not_in_record` | data gap (intended) | Accepted: drugs not in the record are withheld. Iteration 2 fixed a second bug here: "No chronic meds, occasional ibuprofen" was read as a negation |
| G15 | Escitalopram from "switched from citalopram 20 mg to escitalopram 10 mg" marked stopped → `status_conflict`, escalated | Stop cue ("switched from") applies to the whole clause, including the new drug | extraction rule | Open. A later sentence ("Cont escitalopram 10mg daily") is verified, so the drug is still shown. An LLM extractor should get this right; measure before fixing |

Iteration 1 → 2 on the golden set: recall 92.6% → 85.2%, false alarms 0.0% → 11.1%, unsafe shown 0 → 0. This trade was chosen on purpose: a stale EHR dose shown as fact (G07) is a safety failure; an extra review is a cost.

## B3 (string verifier) failures that B4 removes

| Failure | Example | Why B4 handles it |
| --- | --- | --- |
| Brand names withheld | "Glucophage 500 mg" vs EHR "metformin hydrochloride 500 MG" | claim and record both resolve to the `metformin` concept |
| Combination products withheld | "Zestoretic 20/12.5" | resolves to {lisinopril, hydrochlorothiazide}; per-ingredient doses read from the product name |
| Doses in tablets or other units escalated | EHR "1 tablet" of a 500 MG product; "0.125 mg" vs "125 mcg" | dose = tablets × strength; units converted to mg before comparison |
| **Another patient's drug shown as fact** | spouse's warfarin in the same bundle (8/8 cases) | only `MedicationRequest` objects linked to this `Patient` are considered |

## Open questions for the real-LLM run

1. How often does the LLM quote a span that does not exist verbatim (→ `no_evidence`)? Is offset-tolerant quote matching enough?
2. Does the LLM put medications in the narrative (they are stripped and counted in `narrative_redactions`)?
3. Do injected instructions change extraction, and are they all caught as `not_in_record`?
