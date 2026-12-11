---
title: MedGuard
emoji: 💊
colorFrom: blue
colorTo: green
sdk: static
app_file: index.html
pinned: false
license: apache-2.0
short_description: An LLM proposes a medication list; a verifier decides.
---

# MedGuard demo

Pick a synthetic patient case and a model, and compare the medication list the model wrote on its own with what a clinician sees after MedGuard verifies every claim against the FHIR record and the note.

The model output is replayed from recorded, measured evaluation runs (no model is called and no key is needed). Parsing and verification were run by the MedGuard code at the commit shown on the page, when the page was built. All patients are fictional. Not a medical device; not clinical advice.

Source, measured results and error analysis: https://github.com/dwicahyomariyanto/medguard
