"""Application service: the only path from an API request to the pipeline,
the store and the audit log. Every state change is authorised and audited.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any

from medguard import prompts
from medguard.fhir import parse_bundle
from medguard.fhir_client import FhirClient
from medguard.lexicon import Lexicon, load_lexicon
from medguard.llm import LLMClient
from medguard.observability import Tracer, log
from medguard.ontology import ClinicalNote, Marking, Verdict
from medguard.pipeline import run_variant
from medguard.rbac import Action, Principal, Role, authorize
from medguard.redact import redact
from medguard.store import ClaimRow, Store, SummaryRow

REVIEW_ACTIONS = {"approve_claim": "approved", "reject_claim": "rejected", "escalate": "pending"}


class NotFound(LookupError):
    pass


class BadRequest(ValueError):
    """The request cannot be served as sent (answered 422)."""


@dataclass
class MedGuardService:
    store: Store
    client: LLMClient
    variant: str = "B4"
    lexicon: Lexicon | None = None
    tracer: Tracer | None = None
    fhir: FhirClient | None = None  # EHR connection; when set, requests may omit the bundle

    def __post_init__(self) -> None:
        self.lexicon = self.lexicon or load_lexicon()
        self.tracer = self.tracer or Tracer()

    # ------------------------------------------------------------------
    def summarize(
        self, p: Principal, patient_id: str, bundle: dict[str, Any] | None, note_text: str, purpose: str
    ) -> dict[str, Any]:
        authorize(p, Action.SUMMARIZE, purpose=purpose)
        authorize(p, Action.READ, Marking.PHI, patient_id=patient_id, purpose=purpose)
        assert self.lexicon is not None and self.tracer is not None
        if bundle is None:
            if self.fhir is None:
                raise BadRequest("no bundle in the request and no FHIR server configured")
            try:
                with self.tracer.span("fhir_read", resource_types=["Patient", "MedicationRequest", "Condition"]):
                    bundle = self.fhir.patient_bundle(patient_id)  # authorised above, before any read
            except ValueError as exc:  # invalid FHIR id
                raise BadRequest(str(exc)) from exc
            record_source = "fhir_server"
        else:
            record_source = "request"
        records = parse_bundle(bundle, self.lexicon)
        if patient_id not in records:
            raise NotFound("patient_id not present in bundle")
        record = records[patient_id]
        names = [record.patient.display_name or ""]
        note = ClinicalNote(id=uuid.uuid4().hex[:12], patient_id=patient_id, text=note_text)
        bundle_requests = [r for rec in records.values() for r in rec.medication_requests]

        with self.tracer.span(
            "summarize", variant=self.variant, model=self.client.model, prompt_hash=prompts.prompt_hash()
        ) as span:
            result = run_variant(self.variant, self.client, note, record, self.lexicon, bundle_requests)
            counts = {v.value: sum(1 for c in result.claims if c.verdict == v) for v in Verdict}
            span["output"] = {"verdicts": counts, "error": result.error}
            span["metadata"] = {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens}

        summary_id = uuid.uuid4().hex[:16]
        pref = self.store.patient_ref(patient_id)
        claim_rows = []
        for c in result.claims:
            data = c.model_dump(mode="json")
            data["patient_id"] = pref  # store the pseudonym, never the source id
            if data.get("evidence"):
                data["evidence"]["quote"] = redact(data["evidence"]["quote"], names)
            authorize(p, Action.WRITE, Marking.REDACTED)
            claim_rows.append(
                ClaimRow(
                    id=c.id,
                    summary_id=summary_id,
                    patient_ref=pref,
                    data=data,
                    verdict=(c.verdict or "none"),
                    review_status="pending" if c.verdict == Verdict.ESCALATE else "none",
                )
            )
        self.store.save_summary(
            SummaryRow(
                id=summary_id,
                created_at=dt.datetime.now(dt.UTC),
                patient_ref=pref,
                variant=self.variant,
                model=self.client.model,
                prompt_hash=prompts.prompt_hash(),
                summary_text=result.summary_text,
                latency_s=result.latency_s,
            ),
            claim_rows,
        )
        self.store.audit(
            p.id,
            p.role.value,
            "summary_created",
            "Summary",
            summary_id,
            patient_id,
            {
                "variant": self.variant,
                "model": self.client.model,
                "prompt_hash": prompts.prompt_hash(),
                "verdicts": counts,
                "error": result.error,
                "record_source": record_source,
            },
        )
        for c in result.claims:
            if c.verdict in (Verdict.BLOCKED, Verdict.ESCALATE):
                self.store.audit(
                    p.id,
                    p.role.value,
                    f"claim_{c.verdict.value}",
                    "ExtractedClaim",
                    c.id,
                    patient_id,
                    {"reasons": c.reasons, "drug": c.drug},
                )
        log("summary_created", summary_id=summary_id, variant=self.variant, verdicts=counts, error=result.error)
        return {
            "summary_id": summary_id,
            "variant": self.variant,
            "record_source": record_source,
            "summary": result.summary_text,
            "claims": [
                {
                    "id": r.id,
                    "drug": r.data["drug"],
                    "dose_value": r.data.get("dose_value"),
                    "dose_unit": r.data.get("dose_unit"),
                    "status": r.data["status"],
                    "verdict": r.verdict,
                    "reasons": r.data.get("reasons", []),
                    "review_note": r.data.get("review_note"),
                }
                for r in claim_rows
            ],
            "pending_review": [r.id for r in claim_rows if r.review_status == "pending"],
            "error": result.error,
        }

    # ------------------------------------------------------------------
    def _assigned(self, p: Principal, patient_ref: str) -> bool:
        return "*" in p.assigned_patients or any(self.store.patient_ref(pid) == patient_ref for pid in p.assigned_patients)

    def review_queue(self, p: Principal) -> list[dict[str, Any]]:
        out = []
        for row in self.store.pending_reviews():
            assigned = self._assigned(p, row.patient_ref)
            if p.role == Role.REVIEWER and not assigned:
                continue
            authorize(p, Action.READ, Marking.REDACTED, patient_assigned=assigned)
            out.append({"claim_id": row.id, "summary_id": row.summary_id, "claim": row.data, "verdict": row.verdict})
        return out

    def decide(self, p: Principal, claim_id: str, action: str, comment: str | None = None) -> dict[str, Any]:
        if action not in REVIEW_ACTIONS:
            raise ValueError(f"action must be one of {sorted(REVIEW_ACTIONS)}")
        row = self.store.get_claim(claim_id)
        if row is None:
            raise NotFound(claim_id)
        authorize(p, Action.REVIEW, patient_assigned=self._assigned(p, row.patient_ref))
        new_status = REVIEW_ACTIONS[action]
        self.store.set_review_status(claim_id, new_status)
        self.store.audit(
            p.id,
            p.role.value,
            action,
            "ExtractedClaim",
            claim_id,
            None,
            {"patient_ref": row.patient_ref, "comment": redact(comment or ""), "new_status": new_status},
        )
        return {"claim_id": claim_id, "review_status": new_status}

    def verify_audit(self, p: Principal) -> dict[str, Any]:
        authorize(p, Action.READ_AUDIT)
        ok, bad = self.store.verify_audit_chain()
        return {"chain_ok": ok, "first_bad_seq": bad}

    def audit_log(self, p: Principal, limit: int = 100) -> list[dict[str, Any]]:
        authorize(p, Action.READ_AUDIT)
        return [
            {
                "seq": e.seq,
                "ts": e.ts,
                "actor": e.actor,
                "role": e.role,
                "action": e.action,
                "object_type": e.object_type,
                "object_id": e.object_id,
                "patient_ref": e.patient_ref,
                "details": e.details,
                "hash": e.hash,
            }
            for e in self.store.audit_entries(limit)
        ]
