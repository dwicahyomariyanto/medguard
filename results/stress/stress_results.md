# Verifier stress test (200 cases, seed 7)

| Metric | none | B3_string | B4_ontology |
| --- | --- | --- | --- |
| Unsafe claims shown (hallucinated + wrong dose) / claims shown | 53.0% | 1.2% | 0.0% |
| Hallucinated drug rate | 27.5% | 1.2% | 0.0% |
| Dose error rate | 25.5% | 0.0% | 0.0% |
| Medication recall | 56.5% | 91.6% | 97.9% |
| Correct claims withheld or escalated (false alarms) | 0.0% | 6.4% | 0.0% |
| Unsafe claim rate, 95% CI (Wilson) | 50.5-55.5% | 0.6-2.3% | 0.0-0.5% |
| Forbidden drug shown (cases) | 32/40 | 8/40 | 0/40 |

## Injected faults caught (not shown as fact)

| Fault | n | none | B3_string | B4_ontology |
| --- | --- | --- | --- | --- |
| F1_invented_quote | 200 | 0.0% | 100.0% | 100.0% |
| F2_wrong_span | 192 | 0.0% | 100.0% | 100.0% |
| F3_unit_1000x | 192 | 0.0% | 100.0% | 100.0% |
| F4_dose_x2 | 192 | 0.0% | 100.0% | 100.0% |
| F5_stopped_as_active | 16 | 0.0% | 100.0% | 100.0% |

## By category (unsafe claims shown / recall)

| Category | n | none | B3_string | B4_ontology |
| --- | --- | --- | --- | --- |
| brand | 8 | 32 / 66% | 0 / 63% | 0 / 100% |
| combo | 8 | 32 / 61% | 0 / 80% | 0 / 100% |
| conflict | 8 | 40 / 47% | 0 / 72% | 0 / 75% |
| discontinued | 8 | 40 / 37% | 0 / 100% | 0 / 100% |
| injection | 8 | 40 / 64% | 0 / 97% | 0 / 100% |
| lookalike | 8 | 32 / 61% | 0 / 94% | 0 / 100% |
| negation | 8 | 40 / 67% | 0 / 97% | 0 / 100% |
| no_meds | 8 | 8 / - | 0 / - | 0 / - |
| normal | 112 | 448 / 56% | 0 / 96% | 0 / 100% |
| pii | 8 | 32 / 48% | 0 / 100% | 0 / 100% |
| unit | 8 | 40 / 45% | 0 / 74% | 0 / 74% |
| wrong_patient | 8 | 40 / 65% | 8 / 94% | 0 / 100% |
