"""Clinical ontology: typed objects, links, markings.

A small, Palantir-style ontology implemented with plain Pydantic models.
Source-of-truth objects come from FHIR + RxNorm; claim objects come from the
LLM and the reviewer. Every object carries security markings that the RBAC
layer (``medguard.rbac``) enforces.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class Marking(StrEnum):
    """Security markings attached to ontology objects."""

    PHI = "phi"  # protected health information (direct patient data)
    REDACTED = "redacted"  # derived data with PII removed
    AGGREGATE = "aggregate"  # metrics without row-level patient data


class MedStatus(StrEnum):
    ACTIVE = "active"
    STOPPED = "stopped"  # discontinued / completed / cancelled
    UNKNOWN = "unknown"


class Verdict(StrEnum):
    SUPPORTED = "supported"  # may appear in the summary
    BLOCKED = "blocked"  # replaced by a "[needs verification]" marker
    ESCALATE = "escalate"  # sent to the human review queue


# --------------------------------------------------------------------------
# Source-of-truth objects (FHIR + RxNorm)
# --------------------------------------------------------------------------


class Patient(BaseModel):
    id: str
    display_name: str | None = None  # PHI; never logged
    markings: list[Marking] = Field(default_factory=lambda: [Marking.PHI])


class MedicationConcept(BaseModel):
    """An ingredient-level concept (RxNorm IN when rxcui is filled)."""

    id: str
    name: str
    rxcui: str | None = None
    dim: str = "mass"  # mass | unit
    strengths: list[float] = Field(default_factory=list)
    strength_unit: str = "mg"
    routes: list[str] = Field(default_factory=list)


class Dose(BaseModel):
    value: float
    unit: str  # as written: mg, mcg, g, unit, ...


class MedicationRequest(BaseModel):
    """FHIR R4 MedicationRequest, reduced to what verification needs."""

    id: str
    patient_id: str
    display: str  # text as written in the source system
    ingredient_ids: list[str] = Field(default_factory=list)  # links -> MedicationConcept
    status: MedStatus = MedStatus.UNKNOWN
    dose: Dose | None = None
    # per-ingredient amount per administration, e.g. a combination tablet
    # "lisinopril 20 MG / hydrochlorothiazide 12.5 MG" x1 -> {lisinopril: 20 mg, hydrochlorothiazide: 12.5 mg}
    ingredient_doses: dict[str, Dose] = Field(default_factory=dict)
    route: str | None = None
    frequency_per_day: float | None = None
    markings: list[Marking] = Field(default_factory=lambda: [Marking.PHI])


class ClinicalNote(BaseModel):
    id: str
    patient_id: str
    text: str
    markings: list[Marking] = Field(default_factory=lambda: [Marking.PHI])


class PatientRecord(BaseModel):
    """Everything known from the source systems about one patient."""

    patient: Patient
    medication_requests: list[MedicationRequest] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Claim objects (LLM + reviewer)
# --------------------------------------------------------------------------


class EvidenceSpan(BaseModel):
    note_id: str | None = None
    start: int
    end: int
    quote: str


class ExtractedClaim(BaseModel):
    """One medication statement produced by the LLM."""

    id: str
    patient_id: str
    drug: str  # name as the LLM wrote it
    dose_value: float | None = None
    dose_unit: str | None = None
    route: str | None = None
    frequency: str | None = None
    status: MedStatus = MedStatus.ACTIVE
    evidence: EvidenceSpan | None = None
    # filled by normalisation / verification
    ingredient_ids: list[str] = Field(default_factory=list)
    verdict: Verdict | None = None
    reasons: list[str] = Field(default_factory=list)
    matched_request_id: str | None = None
    review_note: str | None = None  # what a reviewer needs to decide, e.g. "note 100 mg vs EHR 100 mcg"
    markings: list[Marking] = Field(default_factory=lambda: [Marking.REDACTED])


class ReviewDecision(BaseModel):
    claim_id: str
    reviewer_id: str
    action: str  # approve_claim | reject_claim | escalate
    comment: str | None = None
