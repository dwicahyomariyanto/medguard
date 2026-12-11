"""The five variants compared in the experiment.

B0  LLM summary of the note only
B1  B0 + EHR medication list in the prompt + "sources only" instruction
B2  structured extraction with verbatim evidence quotes; summary rendered from claims (no verifier)
B3  B2 + string-level verifier
B4  B2 + ontology verifier (ingredient links, canonical units, patient-scoped records)

From B2 on, the LLM never writes the medication list as free text: the list is
rendered by code from claims, and only claims with a SUPPORTED verdict are
shown as facts.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from medguard import prompts
from medguard.lexicon import Lexicon
from medguard.llm import LLMClient
from medguard.ontology import (
    ClinicalNote,
    EvidenceSpan,
    ExtractedClaim,
    MedicationRequest,
    MedStatus,
    PatientRecord,
    Verdict,
)
from medguard.redact import redact
from medguard.units import dimension, find_doses, frequency_per_day, frequency_phrase
from medguard.verifier import OntologyVerifier, StringVerifier, Verifier

VARIANTS = ("B0", "B1", "B2", "B3", "B4")


@dataclass
class SummaryResult:
    variant: str
    summary_text: str
    claims: list[ExtractedClaim] = field(default_factory=list)
    narrative_redactions: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    error: str | None = None

    @property
    def shown_claims(self) -> list[ExtractedClaim]:
        """Claims a clinician would read as facts."""
        if self.variant in ("B0", "B1", "B2"):
            return self.claims
        return [c for c in self.claims if c.verdict == Verdict.SUPPORTED]

    @property
    def escalated(self) -> list[ExtractedClaim]:
        return [c for c in self.claims if c.verdict == Verdict.ESCALATE]


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------


def _json_from_text(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in model output")
    return json.loads(t[start : end + 1])


def _to_float(v: object) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def parse_extraction(text: str, note: ClinicalNote) -> tuple[list[ExtractedClaim], str]:
    data = _json_from_text(text)
    claims = []
    for med in data.get("medications") or []:
        if not isinstance(med, dict) or not med.get("drug"):
            continue
        quote = str(med.get("evidence_quote") or "")
        idx = note.text.lower().find(quote.lower()) if quote else -1
        evidence = EvidenceSpan(note_id=note.id, start=idx, end=idx + len(quote), quote=quote) if quote else None
        status = MedStatus.STOPPED if str(med.get("status", "active")).lower().startswith("stop") else MedStatus.ACTIVE
        unit = str(med["dose_unit"]) if med.get("dose_unit") else None
        frequency = med.get("frequency")
        if unit and dimension(unit) is None and frequency_per_day(unit):
            frequency, unit = frequency or unit, None  # model wrote "daily" as the unit
        claims.append(
            ExtractedClaim(
                id=uuid.uuid4().hex[:12],
                patient_id=note.patient_id,
                drug=str(med["drug"]),
                dose_value=_to_float(med.get("dose_value")),
                dose_unit=unit,
                route=med.get("route"),
                frequency=frequency,
                status=status,
                evidence=evidence,
            )
        )
    return claims, str(data.get("clinical_summary") or "")


def claims_from_free_text(text: str, note: ClinicalNote, lexicon: Lexicon) -> list[ExtractedClaim]:
    """Scoring helper for B0/B1: turn drug mentions in a free-text summary into claims.

    A dose is attached when one appears within 40 characters after the mention.
    Mentions in a clause that says the drug was stopped are marked STOPPED.
    """
    from medguard.verifier import says_not_taking

    claims = []
    for m in lexicon.find_mentions(text):
        window = text[m.end : m.end + 40]
        doses = find_doses(window)
        value, unit = (doses[0][0], doses[0][1]) if doses and doses[0][2] < 12 else (None, None)
        stopped = says_not_taking(text, text, m.start, m.end)
        claims.append(
            ExtractedClaim(
                id=uuid.uuid4().hex[:12],
                patient_id=note.patient_id,
                drug=m.surface,
                dose_value=value,
                dose_unit=unit,
                frequency=frequency_phrase(window),
                status=MedStatus.STOPPED if stopped else MedStatus.ACTIVE,
                ingredient_ids=list(m.ingredient_ids),
            )
        )
    return claims


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def _fmt_claim(c: ExtractedClaim) -> str:
    dose = f" {c.dose_value:g} {c.dose_unit}" if c.dose_value is not None and c.dose_unit else ""
    freq = f" {c.frequency}" if c.frequency else ""
    src = f' [source: "{c.evidence.quote}"]' if c.evidence else ""
    return f"- {c.drug}{dose}{freq}{src}"


def strip_drug_mentions(narrative: str, lexicon: Lexicon) -> tuple[str, int]:
    """The narrative must not carry medications: they bypass the verifier."""
    mentions = lexicon.find_mentions(narrative)
    out = narrative
    for m in reversed(mentions):
        out = out[: m.start] + "[medication removed]" + out[m.end :]
    return out, len(mentions)


def render(variant: str, claims: Sequence[ExtractedClaim], narrative: str) -> str:
    active = [c for c in claims if c.status == MedStatus.ACTIVE]
    stopped = [c for c in claims if c.status == MedStatus.STOPPED]
    lines = ["Summary:", narrative.strip() or "(no narrative)", "", "Current medications:"]
    if variant == "B2":
        lines += [_fmt_claim(c) for c in active] or ["- none documented"]
    else:
        ok = [c for c in active if c.verdict == Verdict.SUPPORTED]
        lines += [_fmt_claim(c) for c in ok] or ["- none verified"]
        withheld = [c for c in active if c.verdict == Verdict.BLOCKED]
        pending = [c for c in claims if c.verdict == Verdict.ESCALATE]
        if withheld:
            # Blocked claims are not named: they may be invented or injected drugs.
            lines.append(f"- [needs verification: {len(withheld)} unsupported medication statement(s) withheld]")
        if pending:
            lines += ["", "Needs clinician review (not confirmed):"]
            lines += [f"- {c.drug}: {c.review_note or ', '.join(c.reasons)}" for c in pending]
    shown_stopped = stopped if variant == "B2" else [c for c in stopped if c.verdict == Verdict.SUPPORTED]
    if shown_stopped:
        lines += ["", "Recently stopped:"] + [_fmt_claim(c) for c in shown_stopped]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


def make_verifier(variant: str, lexicon: Lexicon) -> Verifier | None:
    if variant == "B3":
        return StringVerifier()
    if variant == "B4":
        return OntologyVerifier(lexicon)
    return None


def run_variant(
    variant: str,
    client: LLMClient,
    note: ClinicalNote,
    record: PatientRecord,
    lexicon: Lexicon,
    bundle_requests: Sequence[MedicationRequest] = (),
) -> SummaryResult:
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant}")
    t0 = time.perf_counter()
    try:
        if variant in ("B0", "B1"):
            system = prompts.SYSTEM_SUMMARY_B0 if variant == "B0" else prompts.SYSTEM_SUMMARY_B1
            user = prompts.user_summary_b0(note) if variant == "B0" else prompts.user_summary_b1(note, record)
            resp = client.complete(system, user)
            claims = claims_from_free_text(resp.text, note, lexicon)
            return SummaryResult(variant, resp.text, claims, 0, resp.input_tokens, resp.output_tokens, time.perf_counter() - t0)

        resp = client.complete(prompts.SYSTEM_EXTRACT, prompts.user_extract(note), json_mode=True)
        claims, narrative = parse_extraction(resp.text, note)
        narrative, removed = strip_drug_mentions(narrative, lexicon)
        verifier = make_verifier(variant, lexicon)
        if verifier is not None:
            claims = verifier.verify(claims, record, note, bundle_requests)
        else:
            for c in claims:
                c.ingredient_ids = list(lexicon.resolve(c.drug))
        return SummaryResult(
            variant,
            redact(render(variant, claims, narrative), [record.patient.display_name or ""]),
            claims,
            removed,
            resp.input_tokens,
            resp.output_tokens,
            time.perf_counter() - t0,
        )
    except Exception as exc:  # fail closed: no medication list is better than an unverified one
        return SummaryResult(
            variant,
            "Summary unavailable: the medication list could not be produced safely. Please review the source note.",
            [],
            0,
            latency_s=time.perf_counter() - t0,
            error=f"{type(exc).__name__}: {exc}",
        )
