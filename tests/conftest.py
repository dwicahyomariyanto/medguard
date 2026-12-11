from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from evals.generators import fhir_builder as fb
from medguard.fhir import parse_bundle
from medguard.lexicon import load_lexicon
from medguard.llm import ScriptedClient
from medguard.ontology import ClinicalNote, EvidenceSpan, ExtractedClaim, MedStatus


@pytest.fixture(scope="session")
def lex():
    return load_lexicon()


def make_bundle(extra_patient: bool = False) -> dict:
    res = [
        fb.patient("p1", "Erika", "Beispiel", "female", "1950-01-01"),
        fb.medication_request(
            "mr1", "p1", "metformin hydrochloride 500 MG Oral Tablet", dose_value=1, dose_unit="tablet", per_day=2
        ),
        fb.medication_request("mr2", "p1", "levothyroxine sodium 0.05 MG Oral Tablet", dose_value=50, dose_unit="mcg", per_day=1),
        fb.medication_request(
            "mr3", "p1", "lisinopril 20 MG / hydrochlorothiazide 12.5 MG Oral Tablet", dose_value=1, dose_unit="tablet", per_day=1
        ),
        fb.medication_request(
            "mr4", "p1", "glipizide 5 MG Oral Tablet", status="stopped", dose_value=5, dose_unit="mg", per_day=1
        ),
        fb.medication_request(
            "mr5", "p1", "hydroxyzine hydrochloride 25 MG Oral Tablet", dose_value=25, dose_unit="mg", per_day=3
        ),
    ]
    if extra_patient:
        res += [
            fb.patient("p2", "Max", "Beispiel", "male", "1948-01-01"),
            fb.medication_request("mr9", "p2", "warfarin sodium 5 MG Oral Tablet", dose_value=5, dose_unit="mg", per_day=1),
        ]
    return fb.bundle(res)


NOTE = (
    "72F f/u T2DM, HTN, hypothyroid.\n"
    "Glucophage 500 mg BID. Synthroid 50 mcg daily. Zestoretic 20/12.5 daily.\n"
    "Glipizide stopped in May due to hypoglycemia.\n"
    "Hydroxyzine 25 mg tid prn anxiety. Not on aspirin.\n"
    "Husband takes warfarin 5 mg daily."
)


@pytest.fixture()
def bundle():
    return make_bundle(extra_patient=True)


@pytest.fixture()
def record(lex, bundle):
    return parse_bundle(bundle, lex)["p1"]


@pytest.fixture()
def bundle_requests(lex, bundle):
    return [r for rec in parse_bundle(bundle, lex).values() for r in rec.medication_requests]


@pytest.fixture()
def note():
    return ClinicalNote(id="n1", patient_id="p1", text=NOTE)


def claim(
    drug: str,
    quote: str,
    value: float | None = None,
    unit: str | None = None,
    status: MedStatus = MedStatus.ACTIVE,
    patient_id: str = "p1",
) -> ExtractedClaim:
    idx = NOTE.find(quote)
    return ExtractedClaim(
        id=f"c-{drug}-{value}-{unit}-{status}",
        patient_id=patient_id,
        drug=drug,
        dose_value=value,
        dose_unit=unit,
        status=status,
        evidence=EvidenceSpan(note_id="n1", start=idx, end=idx + len(quote), quote=quote),
    )


def scripted_extraction(meds: list[dict], summary: str = "Stable chronic conditions.") -> ScriptedClient:
    payload = json.dumps({"medications": meds, "clinical_summary": summary})

    def respond(system: str, user: str, json_mode: bool) -> str:
        return payload if json_mode else "Summary text"

    return ScriptedClient(respond)


ResponderT = Callable[[str, str, bool], str]
