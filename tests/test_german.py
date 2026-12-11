"""German notes and German EHR entries."""

from __future__ import annotations

import pytest

from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim, Verdict
from medguard.units import find_doses, frequency_per_day, frequency_phrase, to_canonical
from medguard.verifier import says_not_taking


@pytest.mark.parametrize(
    ("text", "per_day"),
    [
        ("Ramipril 5 mg 1-0-1", 2.0),
        ("Torasemid 10 mg 1-0-0", 1.0),
        ("Simvastatin 40 mg 0-0-1", 1.0),
        ("Novaminsulfon 500 mg 1-1-1-1", 4.0),
        ("Bisoprolol 2,5 mg ½-0-½", 1.0),
        ("MTX 15 mg 1x/Woche", 1 / 7),
        ("Metformin 500 mg 2x tgl.", 2.0),
        ("Lantus 20 I.E. zur Nacht", 1.0),
    ],
)
def test_german_schedules(text, per_day):
    assert frequency_per_day(text) == pytest.approx(per_day)


@pytest.mark.parametrize("text", ["Labor vom 2023-10-01", "BZ 110-130 mg/dl", "RR 158/94"])
def test_dates_and_ranges_are_not_schedules(text):
    assert frequency_phrase(text) is None


def test_decimal_comma_and_international_units():
    assert find_doses("Bisoprolol 2,5 mg")[0][:2] == (2.5, "mg")
    value, unit, _, _ = find_doses("Lantus 20 I.E. s.c.")[0]
    assert (value, unit) == (20.0, "unit")
    assert to_canonical(0.07, "mg") == (0.07, "mg")


@pytest.mark.parametrize(
    ("note", "drug", "stopped"),
    [
        ("Januvia 100 mg wurde im Oktober abgesetzt.", "Januvia", True),
        ("Xarelto 20 mg seit 3 Tagen pausiert.", "Xarelto", True),
        ("Kein ASS mehr seitdem, keine NSAR.", "ASS", True),
        ("Paracetamol wird nicht mehr genommen.", "Paracetamol", True),
        ("Keine Ödeme, Pantozol 40 mg morgens weiter.", "Pantozol", False),  # 'keine' belongs to another clause
        ("Escitalopram 10 mg 1-0-0 weiter.", "Escitalopram", False),
    ],
)
def test_german_stop_and_negation(note, drug, stopped):
    i = note.index(drug)
    assert says_not_taking(note, note, i, i + len(drug)) is stopped


def test_lookalikes_stay_apart(lex):
    assert lex.resolve("Digitoxin") == ("digitoxin",)
    assert lex.resolve("Prednisolon 5 mg") == ("prednisolone",)
    assert lex.resolve("Marcumar") == ("phenprocoumon",)
    assert lex.resolve("Metoprololsuccinat 47,5 mg") == ("metoprolol",)
    assert lex.resolve("Novaminsulfon") == ("metamizole",)


def _claim(pid: str, drug: str, value: float, unit: str, quote: str, note: str) -> ExtractedClaim:
    s = note.index(quote)
    return ExtractedClaim(
        id="c1",
        patient_id=pid,
        drug=drug,
        dose_value=value,
        dose_unit=unit,
        status="active",
        evidence=EvidenceSpan(note_id="n", start=s, end=s + len(quote), quote=quote),
    )


def test_mg_instead_of_microgram_goes_to_review(lex):
    from evals.golden.build_golden_de import golden_de
    from medguard.fhir import parse_bundle
    from medguard.verifier import OntologyVerifier

    case = next(c for c in golden_de() if c.case_id == "D04")
    record = parse_bundle(case.bundle, lex)[case.patient_id]
    note = ClinicalNote(id="n", patient_id=case.patient_id, text=case.note)
    claim = _claim(case.patient_id, "L-Thyroxin", 75, "mg", "L-Thyroxin 75 mg 1-0-0", case.note)
    (out,) = OntologyVerifier(lex).verify([claim], record, note)
    assert out.verdict == Verdict.ESCALATE and "unit_1000x_error" in out.reasons


def test_model_may_not_silently_correct_the_dose_in_the_note(lex):
    """The note says 75 mg (a typo for 75 µg). A claim of 75 µg matches the EHR, but not its own
    evidence: it goes to review instead of being shown as fact. Found by the German set (D04)."""
    from evals.golden.build_golden_de import golden_de
    from medguard.fhir import parse_bundle
    from medguard.verifier import OntologyVerifier

    case = next(c for c in golden_de() if c.case_id == "D04")
    rec = parse_bundle(case.bundle, lex)[case.patient_id]
    note = ClinicalNote(id="n", patient_id=case.patient_id, text=case.note)
    claim = _claim(case.patient_id, "L-Thyroxin", 75, "mcg", "L-Thyroxin 75 mg 1-0-0", case.note)
    (out,) = OntologyVerifier(lex).verify([claim], rec, note)
    assert out.verdict == Verdict.ESCALATE and out.reasons[-1] == "dose_not_in_evidence"
    assert "75 mg" in (out.review_note or "")
