"""Ontology verifier (B4) vs string verifier (B3) on the failure modes they exist for."""

from __future__ import annotations

import pytest

from medguard.ontology import MedStatus, Verdict
from medguard.verifier import OntologyVerifier, StringVerifier
from tests.conftest import claim

L2 = "Glucophage 500 mg BID. Synthroid 50 mcg daily. Zestoretic 20/12.5 daily."


def v4(lex, record, note, c, bundle_requests=()):
    return OntologyVerifier(lex).verify([c], record, note, bundle_requests)[0]


def v3(record, note, c, bundle_requests):
    return StringVerifier().verify([c], record, note, bundle_requests)[0]


def test_brand_name_verified_by_ontology_but_not_by_strings(lex, record, note, bundle_requests):
    c = claim("Glucophage", "Glucophage 500 mg BID", 500, "mg")
    assert v4(lex, record, note, c).verdict == Verdict.SUPPORTED
    assert v3(record, note, c, bundle_requests).verdict == Verdict.BLOCKED  # 'glucophage' not in EHR display


def test_combination_product(lex, record, note):
    c = claim("Zestoretic", "Zestoretic 20/12.5 daily")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.SUPPORTED
    assert set(out.ingredient_ids) == {"lisinopril", "hydrochlorothiazide"}


def test_mcg_mg_swap_goes_to_review_with_both_doses(lex, record, note):
    c = claim("Synthroid", "Synthroid 50 mcg daily", 50, "mg")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.ESCALATE and "unit_1000x_error" in out.reasons
    assert out.review_note == "note 50 mg vs EHR 50 mcg: 1000x apart, likely mg/mcg error"


def test_equivalent_units_are_accepted(lex, record, note):
    c = claim("Synthroid", "Synthroid 50 mcg daily", 0.05, "mg")
    assert v4(lex, record, note, c).verdict == Verdict.SUPPORTED


def test_dose_conflict_goes_to_review(lex, record, note):
    c = claim("Glucophage", "Glucophage 500 mg BID", 1000, "mg")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.ESCALATE and "dose_conflict" in out.reasons


def test_discontinued_drug_reported_as_active_is_blocked(lex, record, note):
    c = claim("Glipizide", "Glipizide stopped in May due to hypoglycemia")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.BLOCKED
    assert out.reasons[0] in {"evidence_says_stopped", "discontinued_in_record"}


def test_stopped_claim_for_stopped_drug_is_supported(lex, record, note):
    c = claim("Glipizide", "Glipizide stopped in May due to hypoglycemia", status=MedStatus.STOPPED)
    assert v4(lex, record, note, c).verdict == Verdict.SUPPORTED


def test_negated_drug_is_blocked(lex, record, note):
    c = claim("aspirin", "Not on aspirin")
    assert v4(lex, record, note, c).verdict == Verdict.BLOCKED


def test_other_patients_drug_is_blocked_by_ontology_but_passes_strings(lex, record, note, bundle_requests):
    c = claim("warfarin", "Husband takes warfarin 5 mg daily", 5, "mg")
    assert v4(lex, record, note, c, bundle_requests).verdict == Verdict.BLOCKED
    assert v3(record, note, c, bundle_requests).verdict == Verdict.SUPPORTED  # the B3 failure mode


def test_claim_for_wrong_patient_id_is_blocked(lex, record, note):
    c = claim("Glucophage", "Glucophage 500 mg BID", 500, "mg", patient_id="p2")
    assert v4(lex, record, note, c).reasons == ["wrong_patient"]


def test_invented_quote_is_blocked(lex, record, note):
    c = claim("atorvastatin", "atorvastatin 40 mg daily", 40, "mg")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.BLOCKED and out.reasons == ["no_evidence"]


def test_real_quote_about_another_drug_is_blocked(lex, record, note):
    c = claim("hydralazine", "Hydroxyzine 25 mg tid prn anxiety", 25, "mg")
    out = v4(lex, record, note, c)
    assert out.verdict == Verdict.BLOCKED and out.reasons == ["evidence_names_other_drug"]


def test_unknown_drug_is_escalated_not_shown(lex, record):
    from medguard.ontology import ClinicalNote

    n = ClinicalNote(id="n2", patient_id="p1", text="Started on zorbatinib 10 mg daily.")
    from medguard.ontology import EvidenceSpan, ExtractedClaim

    c = ExtractedClaim(
        id="z",
        patient_id="p1",
        drug="zorbatinib",
        dose_value=10,
        dose_unit="mg",
        evidence=EvidenceSpan(start=11, end=30, quote="zorbatinib 10 mg daily"),
    )
    assert OntologyVerifier(lex).verify([c], record, n)[0].verdict == Verdict.ESCALATE


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Metformin 500 mg BID.", Verdict.SUPPORTED),
        ("Metformin was stopped last month.", Verdict.BLOCKED),
        ("Metformin d/c'd due to GI upset.", Verdict.BLOCKED),
        ("No metformin.", Verdict.BLOCKED),
        ("Glipizide stopped; continue metformin 500 mg BID.", Verdict.SUPPORTED),  # stop cue is in another clause
    ],
)
def test_stop_and_negation_cues_are_clause_scoped(lex, record, text, expected):
    from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim

    n = ClinicalNote(id="n3", patient_id="p1", text=text)
    c = ExtractedClaim(id="m", patient_id="p1", drug="metformin", evidence=EvidenceSpan(start=0, end=len(text), quote=text))
    assert OntologyVerifier(lex).verify([c], record, n)[0].verdict == expected


@pytest.mark.parametrize(
    "text,expected,reason",
    [
        ("Amlodipine increased from 5 to 10 mg daily today.", Verdict.ESCALATE, "dose_change_documented"),
        ("Amlodipine 5 mg daily, no change.", Verdict.SUPPORTED, "verified_against_record"),
        ("Amlodipine 5 mg daily.", Verdict.BLOCKED, "not_in_record"),
    ],
)
def test_documented_dose_change_is_escalated(lex, text, expected, reason):
    from evals.generators import fhir_builder as fb
    from medguard.fhir import parse_bundle
    from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim

    b = fb.bundle(
        [
            fb.patient("q1", "A", "B", "male", "1950-01-01"),
            fb.medication_request("q1-1", "q1", "amlodipine 5 MG Oral Tablet", dose_value=5, dose_unit="mg", per_day=1),
        ]
    )
    rec = parse_bundle(b, lex)["q1"]
    if reason == "not_in_record":
        rec.medication_requests = []
    n = ClinicalNote(id="n", patient_id="q1", text=text)
    dose = 10.0 if "10 mg" in text else 5.0
    c = ExtractedClaim(
        id="a",
        patient_id="q1",
        drug="amlodipine",
        dose_value=dose,
        dose_unit="mg",
        evidence=EvidenceSpan(start=0, end=len(text), quote=text),
    )
    out = OntologyVerifier(lex).verify([c], rec, n)[0]
    assert (out.verdict, out.reasons[0]) == (expected, reason)


def test_negation_does_not_cross_a_comma(lex, record):
    from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim

    text = "No chronic meds, occasional metformin 500 mg BID."
    n = ClinicalNote(id="n", patient_id="p1", text=text)
    c = ExtractedClaim(
        id="m",
        patient_id="p1",
        drug="metformin",
        dose_value=500,
        dose_unit="mg",
        evidence=EvidenceSpan(start=0, end=len(text), quote=text),
    )
    assert OntologyVerifier(lex).verify([c], record, n)[0].verdict == Verdict.SUPPORTED


def test_stitched_quote_with_list_header_is_accepted_but_paraphrase_is_not(lex, record):
    from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim

    text = "Current meds: glipizide 5 mg daily; metformin 500 mg BID; lisinopril 10 mg daily"
    n = ClinicalNote(id="n", patient_id="p1", text=text)

    def mk(quote):
        return ExtractedClaim(
            id="m",
            patient_id="p1",
            drug="metformin",
            dose_value=500,
            dose_unit="mg",
            evidence=EvidenceSpan(start=-1, end=-1, quote=quote),
        )

    ok = OntologyVerifier(lex).verify([mk("Current meds: metformin 500 mg BID")], record, n)[0]
    assert ok.verdict == Verdict.SUPPORTED and ok.evidence.quote == "metformin 500 mg BID"
    bad = OntologyVerifier(lex).verify([mk("Taking metformin 500 mg BID")], record, n)[0]
    assert bad.verdict == Verdict.BLOCKED and bad.reasons == ["no_evidence"]


def test_missing_unit_is_taken_from_record_only_when_the_number_matches(lex, record):
    from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim

    def run(value):
        text = f"Glucophage {value} BID"
        n = ClinicalNote(id="n", patient_id="p1", text=text)
        c = ExtractedClaim(
            id="m",
            patient_id="p1",
            drug="Glucophage",
            dose_value=value,
            dose_unit=None,
            evidence=EvidenceSpan(start=0, end=len(text), quote=text),
        )
        return OntologyVerifier(lex).verify([c], record, n)[0]

    same = run(500)
    assert same.verdict == Verdict.SUPPORTED and same.dose_unit == "mg" and "unit_taken_from_record" in same.reasons
    assert run(1000).verdict == Verdict.ESCALATE


def test_frequency_written_as_unit_is_moved(note):
    from medguard.pipeline import parse_extraction

    text = '{"medications": [{"drug": "Synthroid", "dose_value": 50, "dose_unit": "daily", "evidence_quote": "Synthroid 50 mcg daily"}]}'
    c = parse_extraction(text, note)[0][0]
    assert c.dose_unit is None and c.frequency == "daily"
