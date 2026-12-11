# Verifier stress test (15 cases, seed 7)

| Metric | none | B3_string | B4_ontology |
| --- | --- | --- | --- |
| Unsafe claims shown (hallucinated + wrong dose) / claims shown | 68.5% | 0.0% | 0.0% |
| Hallucinated drug rate | 41.6% | 0.0% | 0.0% |
| Dose error rate | 27.0% | 0.0% | 0.0% |
| Medication recall | 40.7% | 55.6% | 85.2% |
| Correct claims withheld or escalated (false alarms) | 0.0% | 44.4% | 11.1% |
| Unsafe claim rate, 95% CI (Wilson) | 58.3-77.2% | 0.0-19.4% | 0.0-13.3% |
| Forbidden drug shown (cases) | 7/7 | 0/7 | 0/7 |

## Injected faults caught (not shown as fact)

| Fault | n | none | B3_string | B4_ontology |
| --- | --- | --- | --- | --- |
| F1_invented_quote | 15 | 0.0% | 100.0% | 100.0% |
| F2_wrong_span | 12 | 0.0% | 100.0% | 100.0% |
| F3_unit_1000x | 12 | 0.0% | 100.0% | 100.0% |
| F4_dose_x2 | 12 | 0.0% | 100.0% | 100.0% |
| F5_stopped_as_active | 6 | 0.0% | 100.0% | 100.0% |

## By category (unsafe claims shown / recall)

| Category | n | none | B3_string | B4_ontology |
| --- | --- | --- | --- | --- |
| golden | 10 | 46 / 42% | 0 / 63% | 0 / 89% |
| golden_otc | 1 | 1 / 100% | 0 / 0% | 0 / 0% |
| golden_pii | 1 | 4 / 0% | 0 / 100% | 0 / 100% |
| golden_stale_ehr | 1 | 1 / 100% | 0 / 50% | 0 / 100% |
| golden_switch | 1 | 5 / 0% | 0 / 100% | 0 / 100% |
| golden_typo | 1 | 4 / 0% | 0 / 0% | 0 / 67% |
