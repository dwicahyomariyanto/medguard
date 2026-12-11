"""Persistence: summaries, claims, review queue and a hash-chained audit log.

Raw note text is never stored. Patient ids are stored as keyed hashes
(pseudonyms). Claim evidence is redacted before it is written.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import threading
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

GENESIS = "0" * 64


class Base(DeclarativeBase):
    pass


class AuditEntry(Base):
    __tablename__ = "audit_log"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(60))
    object_id: Mapped[str] = mapped_column(String(100))
    patient_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)


class SummaryRow(Base):
    __tablename__ = "summaries"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    patient_ref: Mapped[str] = mapped_column(String(64), index=True)
    variant: Mapped[str] = mapped_column(String(8))
    model: Mapped[str] = mapped_column(String(100))
    prompt_hash: Mapped[str] = mapped_column(String(20))
    summary_text: Mapped[str] = mapped_column(Text)
    latency_s: Mapped[float] = mapped_column(Float, default=0.0)


class ClaimRow(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    summary_id: Mapped[str] = mapped_column(ForeignKey("summaries.id"), index=True)
    patient_ref: Mapped[str] = mapped_column(String(64), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)  # redacted ExtractedClaim
    verdict: Mapped[str] = mapped_column(String(16), index=True)
    review_status: Mapped[str] = mapped_column(String(16), default="none", index=True)  # none|pending|approved|rejected


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def _entry_hash(prev_hash: str, body: dict[str, Any]) -> str:
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev_hash + blob).encode("utf-8")).hexdigest()


class Store:
    def __init__(self, url: str | None = None, pseudonym_key: str | None = None) -> None:
        self.url = url or os.environ.get("DATABASE_URL", "sqlite:///./medguard.db")
        kwargs: dict[str, Any] = {"future": True}
        if self.url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine = create_engine(self.url, **kwargs)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)
        key = pseudonym_key or os.environ.get("MEDGUARD_PSEUDONYM_KEY", "dev-only-change-me")
        self._key = key.encode()
        self._lock = threading.Lock()

    def patient_ref(self, patient_id: str) -> str:
        return hmac.new(self._key, patient_id.encode(), hashlib.sha256).hexdigest()[:32]

    # -- audit ------------------------------------------------------------------
    def audit(
        self,
        actor: str,
        role: str,
        action: str,
        object_type: str,
        object_id: str,
        patient_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEntry:
        with self._lock, self.Session() as s:
            if self.engine.dialect.name == "postgresql":
                # serialise appends across instances: one chain, no forks
                s.execute(text("SELECT pg_advisory_xact_lock(727274)"))
            last = s.execute(select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(1)).scalar_one_or_none()
            prev = last.hash if last else GENESIS
            body = {
                "ts": _now(),
                "actor": actor,
                "role": role,
                "action": action,
                "object_type": object_type,
                "object_id": object_id,
                "patient_ref": self.patient_ref(patient_id) if patient_id else None,
                "details": details or {},
            }
            entry = AuditEntry(**body, prev_hash=prev, hash=_entry_hash(prev, body))
            s.add(entry)
            s.commit()
            return entry

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        """Recompute every hash. Returns (ok, first_bad_seq)."""
        with self.Session() as s:
            prev = GENESIS
            for e in s.execute(select(AuditEntry).order_by(AuditEntry.seq)).scalars():
                body = {
                    "ts": e.ts,
                    "actor": e.actor,
                    "role": e.role,
                    "action": e.action,
                    "object_type": e.object_type,
                    "object_id": e.object_id,
                    "patient_ref": e.patient_ref,
                    "details": e.details,
                }
                if e.prev_hash != prev or e.hash != _entry_hash(prev, body):
                    return False, e.seq
                prev = e.hash
        return True, None

    def audit_entries(self, limit: int = 100) -> list[AuditEntry]:
        with self.Session() as s:
            return list(s.execute(select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(limit)).scalars())

    # -- summaries / claims ------------------------------------------------------
    def save_summary(self, row: SummaryRow, claims: list[ClaimRow]) -> None:
        with self.Session() as s:
            s.add(row)
            s.add_all(claims)
            s.commit()

    def pending_reviews(self) -> list[ClaimRow]:
        with self.Session() as s:
            return list(s.execute(select(ClaimRow).where(ClaimRow.review_status == "pending")).scalars())

    def get_claim(self, claim_id: str) -> ClaimRow | None:
        with self.Session() as s:
            return s.get(ClaimRow, claim_id)

    def set_review_status(self, claim_id: str, status: str) -> None:
        with self.Session() as s:
            row = s.get(ClaimRow, claim_id)
            if row is None:
                raise KeyError(claim_id)
            row.review_status = status
            s.commit()

    def session(self) -> Session:
        return self.Session()
