"""Deterministic verifiers. The LLM proposes; these decide.

* ``StringVerifier`` (variant B3): the same checks done the naive way -
  substring matching on drug names, raw dose strings, every
  MedicationRequest in the bundle.
* ``OntologyVerifier`` (variant B4): checks run over the ontology - claims are
  resolved to ingredient concepts, doses converted to canonical units, and
  only MedicationRequests linked to *this* patient are considered.

B3 vs B4 is the ablation that tests whether the ontology earns its keep.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Protocol

from medguard.lexicon import Lexicon
from medguard.ontology import (
    ClinicalNote,
    ExtractedClaim,
    MedicationRequest,
    MedStatus,
    PatientRecord,
    Verdict,
)
from medguard.units import dimension, find_doses, same_amount, to_canonical

# Cues anywhere in the clause that mean "this drug is not being taken" (English, German).
STOP_CUES = re.compile(
    r"\b(stopped|discontinued|discontinue|d/c'?d|d/c|held|no longer|quit|ceased|"
    r"not taking|taken off|switched (?:off|from)|was on|"
    r"abgesetzt|pausiert|nicht mehr|beendet|abgebrochen|ausgeschlichen|gestoppt|nimmt (?:es |sie |ihn )?nicht)\b",
    re.IGNORECASE,
)
# Negations that only count when they come *before* the drug in the clause.
NEG_BEFORE = re.compile(
    r"\b(no|not on|denies|never|without|nil|kein|keine|keinen|keinem|keiner|keinerlei|ohne|verneint|nie)\b", re.IGNORECASE
)
# A documented dose change means the EHR may be stale: never auto-confirm a dose here.
CHANGE_CUES = re.compile(
    r"\b(increased|increase|decreased|decrease|reduced?|titrated?|uptitrated?|(?<!no )changed?|adjusted|"
    r"switched|went up|went down|from \d[\d.]*\s*\w*\s+to|"
    r"erhöht|gesteigert|reduziert|verringert|halbiert|verdoppelt|angepasst|umgestellt|auftitriert|abdosiert|"
    r"von \d[\d.,]*\s*\w*\s+auf)\b",
    re.IGNORECASE,
)
_CLAUSE_SPLIT = re.compile(
    r"[.;\n]|,\s*(?:but|continue|cont\.?|and continue|aber|weiter)\b|\bbut\b|\baber\b|\bjedoch\b", re.IGNORECASE
)


class Verifier(Protocol):
    name: str

    def verify(
        self,
        claims: Sequence[ExtractedClaim],
        record: PatientRecord,
        note: ClinicalNote,
        bundle_requests: Sequence[MedicationRequest] = (),
    ) -> list[ExtractedClaim]: ...


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


_FRAGMENT_SPLIT = re.compile(r"\s*[:;]\s*|\s*\.\.\.\s*|\s*\u2026\s*")


def verbatim_evidence(claim: ExtractedClaim, note: ClinicalNote) -> str | None:
    """The verbatim note text that backs the claim, or None.

    Accepted: the quote itself, or a quote stitched from fragments (models often
    prepend a list header: "Current meds: escitalopram 10 mg po daily") when
    every fragment occurs verbatim in the note. Paraphrases ("Taking metformin
    1000mg BID" for "Taking Januvia ... and metformin 1000mg BID") are rejected.
    """
    ev = claim.evidence
    if ev is None or not ev.quote.strip():
        return None
    flat = _norm_ws(note.text)
    if 0 <= ev.start < ev.end <= len(note.text) and _norm_ws(note.text[ev.start : ev.end]) == _norm_ws(ev.quote):
        return ev.quote
    if _norm_ws(ev.quote) in flat:
        return ev.quote
    fragments = [f for f in _FRAGMENT_SPLIT.split(ev.quote) if f.strip()]
    if len(fragments) > 1 and all(_norm_ws(f) in flat for f in fragments):
        return max(fragments, key=len)  # the clause, not the header
    return None


def evidence_ok(claim: ExtractedClaim, note: ClinicalNote) -> bool:
    """Span must exist in the note and its text must match the quote."""
    return verbatim_evidence(claim, note) is not None


def says_not_taking(note_text: str, quote: str, mention_start_in_quote: int, mention_end_in_quote: int) -> bool:
    """True if the clause holding the drug mention says it is stopped or negated."""
    base = note_text.lower().find(quote.lower())
    if base < 0:
        text, ms, me = quote, mention_start_in_quote, mention_end_in_quote
    else:
        text, ms, me = note_text, base + mention_start_in_quote, base + mention_end_in_quote
    bounds = [m for m in _CLAUSE_SPLIT.finditer(text)]
    start = max([b.end() for b in bounds if b.end() <= ms], default=0)
    end = min([b.start() for b in bounds if b.start() >= me], default=len(text))
    clause_before = text[start:ms].rsplit(",", 1)[-1]  # "No chronic meds, occasional ibuprofen": 'no' does not reach
    clause = text[start:end]
    return bool(STOP_CUES.search(clause) or NEG_BEFORE.search(clause_before))


def clause_mentions_change(note_text: str, quote: str) -> bool:
    return bool(CHANGE_CUES.search(quote))


def _set_verdict(
    c: ExtractedClaim, verdict: Verdict, reason: str, req_id: str | None = None, note: str | None = None
) -> ExtractedClaim:
    c.verdict = verdict
    c.reasons.append(reason)
    c.matched_request_id = req_id
    if note:
        c.review_note = note
    return c


def _fmt(value: float, unit: str) -> str:
    return f"{value:g} {unit}"


# ---------------------------------------------------------------------------
# B3: string-level verifier
# ---------------------------------------------------------------------------


class StringVerifier:
    name = "string"

    def verify(
        self,
        claims: Sequence[ExtractedClaim],
        record: PatientRecord,
        note: ClinicalNote,
        bundle_requests: Sequence[MedicationRequest] = (),
    ) -> list[ExtractedClaim]:
        requests = list(bundle_requests) or record.medication_requests
        out = []
        for claim in claims:
            c = claim.model_copy(deep=True)
            drug = c.drug.strip().lower()
            if not evidence_ok(c, note) or drug not in (c.evidence.quote.lower() if c.evidence else ""):
                out.append(_set_verdict(c, Verdict.BLOCKED, "no_evidence"))
                continue
            matches = [r for r in requests if drug and (drug in r.display.lower() or r.display.lower() in drug)]
            if not matches:
                out.append(_set_verdict(c, Verdict.BLOCKED, "not_in_record"))
                continue
            req = matches[0]
            if req.status == MedStatus.STOPPED and c.status == MedStatus.ACTIVE:
                out.append(_set_verdict(c, Verdict.BLOCKED, "discontinued_in_record", req.id))
                continue
            if c.dose_value is not None and req.dose is not None:
                a = f"{c.dose_value:g} {(c.dose_unit or '').lower()}"
                b = f"{req.dose.value:g} {req.dose.unit.lower()}"
                if a != b:
                    out.append(_set_verdict(c, Verdict.ESCALATE, "dose_conflict", req.id))
                    continue
            out.append(_set_verdict(c, Verdict.SUPPORTED, "matched_record", req.id))
        return out


# ---------------------------------------------------------------------------
# B4: ontology verifier
# ---------------------------------------------------------------------------

_MULTIPLES = (0.25, 0.5, 1, 1.5, 2, 3, 4)


class OntologyVerifier:
    name = "ontology"

    def __init__(self, lexicon: Lexicon) -> None:
        self.lex = lexicon

    def _plausible_strength(self, ingredient_id: str, canonical: tuple[float, str]) -> bool:
        concept = self.lex.concept(ingredient_id)
        if not concept.strengths:
            return True
        unit_canon = to_canonical(1.0, concept.strength_unit)
        if unit_canon is None or unit_canon[1] != canonical[1]:
            return True
        for s in concept.strengths:
            for k in _MULTIPLES:
                if same_amount((s * k * unit_canon[0], unit_canon[1]), canonical):
                    return True
        return False

    def verify(
        self,
        claims: Sequence[ExtractedClaim],
        record: PatientRecord,
        note: ClinicalNote,
        bundle_requests: Sequence[MedicationRequest] = (),
    ) -> list[ExtractedClaim]:
        out = []
        for claim in claims:
            out.append(self._verify_one(claim.model_copy(deep=True), record, note))
        return out

    def _verify_one(self, c: ExtractedClaim, record: PatientRecord, note: ClinicalNote) -> ExtractedClaim:
        # 0. link: claim -> patient
        if c.patient_id != record.patient.id or note.patient_id != record.patient.id:
            return _set_verdict(c, Verdict.BLOCKED, "wrong_patient")

        # 1. link: claim -> MedicationConcept
        c.ingredient_ids = list(self.lex.resolve(c.drug))
        if not c.ingredient_ids:
            return _set_verdict(c, Verdict.ESCALATE, "unknown_drug", None, "drug name not in the lexicon")

        # 2. link: claim -> EvidenceSpan, and the span must name the same concept
        verbatim = verbatim_evidence(c, note)
        if verbatim is None:
            return _set_verdict(c, Verdict.BLOCKED, "no_evidence")
        assert c.evidence is not None
        if verbatim != c.evidence.quote:
            start = note.text.lower().find(verbatim.lower())
            c.evidence = c.evidence.model_copy(update={"quote": verbatim, "start": start, "end": start + len(verbatim)})
            c.reasons.append("evidence_trimmed_to_verbatim_fragment")
        mentions = [m for m in self.lex.find_mentions(c.evidence.quote) if set(m.ingredient_ids) & set(c.ingredient_ids)]
        if not mentions:
            return _set_verdict(c, Verdict.BLOCKED, "evidence_names_other_drug")

        # 3. the clause naming the drug must not say it was stopped / negated
        if c.status == MedStatus.ACTIVE and all(says_not_taking(note.text, c.evidence.quote, m.start, m.end) for m in mentions):
            return _set_verdict(c, Verdict.BLOCKED, "evidence_says_stopped")

        # 4. link: claim -> MedicationRequest of this patient, by ingredient
        want = set(c.ingredient_ids)
        matches = [r for r in record.medication_requests if r.patient_id == record.patient.id and want & set(r.ingredient_ids)]
        if not matches:
            return _set_verdict(c, Verdict.BLOCKED, "not_in_record")
        active = [r for r in matches if r.status == MedStatus.ACTIVE]

        # 5. status
        if c.status == MedStatus.ACTIVE and not active:
            return _set_verdict(c, Verdict.BLOCKED, "discontinued_in_record", matches[0].id)
        if c.status == MedStatus.STOPPED and active:
            return _set_verdict(c, Verdict.ESCALATE, "status_conflict", active[0].id, "note says stopped; EHR says active")
        req = (active or matches)[0]

        # 6. dose, in canonical units (combination products: ingredient doses are not compared)
        if len(want) > 1:
            return _set_verdict(c, Verdict.SUPPORTED, "verified_against_record", req.id)
        if c.dose_value is not None and clause_mentions_change(note.text, c.evidence.quote):
            rec = req.ingredient_doses.get(c.ingredient_ids[0]) or req.dose
            ehr = f"EHR {_fmt(rec.value, rec.unit)}" if rec else "EHR dose not recorded"
            return _set_verdict(
                c,
                Verdict.ESCALATE,
                "dose_change_documented",
                req.id,
                f"note documents a dose change to {_fmt(c.dose_value, c.dose_unit or '')}; {ehr}",
            )
        if c.dose_value is not None and (c.dose_unit is None or dimension(c.dose_unit) is None):
            # "spironolactone 25 daily": no unit in the note. Accept only if the number equals the
            # record's dose; the unit then comes from the record, never from a guess.
            rec = req.ingredient_doses.get(c.ingredient_ids[0]) or (req.dose if len(req.ingredient_ids) == 1 else None)
            if rec is not None and dimension(rec.unit) is not None and abs(rec.value - c.dose_value) < 1e-9:
                c.dose_unit = rec.unit
                c.reasons.append("unit_taken_from_record")
            else:
                return _set_verdict(c, Verdict.ESCALATE, "dose_unit_missing", req.id, "dose without a unit")
        if c.dose_value is not None:
            claim_amt = to_canonical(c.dose_value, c.dose_unit)
            assert claim_amt is not None
            concept_dims = {self.lex.concept(i).dim for i in c.ingredient_ids}
            if dimension(c.dose_unit) not in concept_dims:
                return _set_verdict(c, Verdict.BLOCKED, "unit_dimension_mismatch", req.id)
            rec_dose = req.ingredient_doses.get(c.ingredient_ids[0]) if len(want) == 1 else None
            if rec_dose is None and len(want) == 1 and len(req.ingredient_ids) == 1:
                rec_dose = req.dose
            if rec_dose is not None and len(want) == 1:
                rec_amt = to_canonical(rec_dose.value, rec_dose.unit)
                if rec_amt is not None and not same_amount(claim_amt, rec_amt):
                    ratio = claim_amt[0] / rec_amt[0] if rec_amt[0] else 0
                    both = f"note {_fmt(c.dose_value, c.dose_unit or '')} vs EHR {_fmt(rec_dose.value, rec_dose.unit)}"
                    if ratio and (same_amount((ratio, "x"), (1000.0, "x")) or same_amount((ratio, "x"), (0.001, "x"))):
                        # Never shown as fact, but named for review: the drug is real, one of the doses is wrong.
                        return _set_verdict(
                            c, Verdict.ESCALATE, "unit_1000x_error", req.id, f"{both}: 1000x apart, likely mg/mcg error"
                        )
                    return _set_verdict(c, Verdict.ESCALATE, "dose_conflict", req.id, both)
            if len(want) == 1 and not self._plausible_strength(c.ingredient_ids[0], claim_amt):
                return _set_verdict(
                    c,
                    Verdict.ESCALATE,
                    "implausible_strength",
                    req.id,
                    f"{_fmt(c.dose_value, c.dose_unit or '')} is not a multiple of a marketed strength",
                )
            # the dose agrees with the record; it must also be the dose the evidence states
            # (a model must not silently "correct" the note to match the EHR; German set, D04)
            quoted = [to_canonical(v, u) for v, u, _, _ in find_doses(c.evidence.quote)]
            quoted_amts = [q for q in quoted if q is not None]
            if quoted_amts and not any(same_amount(claim_amt, q) for q in quoted_amts):
                said = ", ".join(_fmt(v, u) for v, u, _, _ in find_doses(c.evidence.quote))
                return _set_verdict(
                    c,
                    Verdict.ESCALATE,
                    "dose_not_in_evidence",
                    req.id,
                    f"claim {_fmt(c.dose_value, c.dose_unit or '')} but the note says {said}",
                )

        return _set_verdict(c, Verdict.SUPPORTED, "verified_against_record", req.id)
