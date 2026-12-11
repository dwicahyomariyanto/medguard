"""Role-, marking- and purpose-based access control over ontology objects.

Policy (deny by default):

| Role              | PHI objects                     | Claims (redacted) | Aggregates | Review actions | Audit log |
| ----------------- | ------------------------------- | ----------------- | ---------- | -------------- | --------- |
| reviewer          | read, assigned patients only    | read              | read       | yes (assigned) | no        |
| engineer          | no                              | read              | read       | no             | no        |
| summarizer        | read, purpose=summarization     | write             | no         | no             | no        |
| auditor           | no                              | read              | read       | no             | read      |
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from medguard.ontology import Marking


class Role(StrEnum):
    REVIEWER = "reviewer"
    ENGINEER = "engineer"
    SUMMARIZER = "summarizer"
    AUDITOR = "auditor"


class Action(StrEnum):
    READ = "read"
    WRITE = "write"
    REVIEW = "review"  # approve_claim | reject_claim | escalate
    READ_AUDIT = "read_audit"
    SUMMARIZE = "summarize"


@dataclass(frozen=True)
class Principal:
    id: str
    role: Role
    assigned_patients: frozenset[str] = field(default_factory=frozenset)  # "*" = all
    purposes: frozenset[str] = field(default_factory=frozenset)

    def assigned(self, patient_id: str | None) -> bool:
        return patient_id is not None and ("*" in self.assigned_patients or patient_id in self.assigned_patients)


class AccessDenied(PermissionError):
    pass


def authorize(
    p: Principal,
    action: Action,
    marking: Marking | None = None,
    patient_id: str | None = None,
    purpose: str | None = None,
    patient_assigned: bool | None = None,
) -> None:
    """Raise AccessDenied unless the policy explicitly allows the request.

    ``patient_assigned`` lets callers that only hold a pseudonymous patient
    reference pass the result of their own assignment check.
    """
    assigned = patient_assigned if patient_assigned is not None else p.assigned(patient_id)
    allowed = False
    if action == Action.SUMMARIZE:
        allowed = p.role == Role.SUMMARIZER and purpose == "summarization" and purpose in p.purposes
    elif action == Action.READ_AUDIT:
        allowed = p.role == Role.AUDITOR
    elif action == Action.REVIEW:
        allowed = p.role == Role.REVIEWER and assigned
    elif action == Action.WRITE:
        allowed = p.role == Role.SUMMARIZER and marking == Marking.REDACTED
    elif action == Action.READ:
        if marking == Marking.PHI:
            allowed = (p.role == Role.REVIEWER and assigned) or (
                p.role == Role.SUMMARIZER and purpose == "summarization" and purpose in p.purposes
            )
        elif marking == Marking.REDACTED:
            allowed = assigned if p.role == Role.REVIEWER else p.role in (Role.ENGINEER, Role.SUMMARIZER, Role.AUDITOR)
        elif marking == Marking.AGGREGATE:
            allowed = p.role in (Role.REVIEWER, Role.ENGINEER, Role.AUDITOR)
    if not allowed:
        raise AccessDenied(f"{p.role.value} may not {action.value} {marking.value if marking else ''}".strip())
