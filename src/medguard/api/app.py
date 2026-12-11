"""HTTP API.

Auth: `X-API-Key` header. Keys are configured as SHA-256 hashes in
MEDGUARD_API_KEYS (JSON) so plaintext keys never sit in config:

    {"<sha256 of key>": {"id": "ehr-gateway", "role": "summarizer", "purposes": ["summarization"]},
     "<sha256 of key>": {"id": "dr-weber", "role": "reviewer", "patients": ["pt-0001", "pt-0002"]},
     "<sha256 of key>": {"id": "audit-team", "role": "auditor"}}
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from medguard import __version__, demo
from medguard.fhir_client import FhirClient, FhirError, PatientNotFound
from medguard.llm import client_from_spec
from medguard.observability import log, setup_logging
from medguard.rbac import AccessDenied, Principal, Role
from medguard.service import BadRequest, MedGuardService, NotFound
from medguard.store import Store

MAX_BODY_BYTES = int(os.environ.get("MAX_BODY_BYTES", 1_000_000))
MAX_NOTE_CHARS = int(os.environ.get("MAX_NOTE_CHARS", 20_000))


# ---------------------------------------------------------------------------
# auth + rate limiting
# ---------------------------------------------------------------------------


def _load_keys() -> dict[str, Principal]:
    raw = os.environ.get("MEDGUARD_API_KEYS", "{}")
    if raw.strip().startswith("@"):
        raw = Path(raw.strip()[1:]).read_text()
    out = {}
    for digest, cfg in json.loads(raw).items():
        out[digest.lower()] = Principal(
            id=cfg["id"],
            role=Role(cfg["role"]),
            assigned_patients=frozenset(cfg.get("patients", [])),
            purposes=frozenset(cfg.get("purposes", [])),
        )
    return out


class RateLimiter:
    """Token bucket per principal. In-memory: use Redis when running >1 instance."""

    def __init__(self, per_minute: int) -> None:
        self.rate = per_minute / 60.0
        self.capacity = float(per_minute)
        self._state: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._state.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens < 1:
                self._state[key] = (tokens, now)
                return False
            self._state[key] = (tokens - 1, now)
            return True


# ---------------------------------------------------------------------------
# request models
# ---------------------------------------------------------------------------


class SummaryRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=100)
    bundle: dict[str, Any] | None = None  # omit to read the record from the configured FHIR server
    note: str = Field(min_length=1)
    purpose: str = "summarization"


class DecisionRequest(BaseModel):
    action: str
    comment: str | None = Field(default=None, max_length=2000)


# ---------------------------------------------------------------------------
# app factory
# ---------------------------------------------------------------------------


def create_app(
    service: MedGuardService | None = None, keys: dict[str, Principal] | None = None, rate_per_minute: int | None = None
) -> FastAPI:
    setup_logging()
    if service is None:
        model = os.environ.get("MEDGUARD_MODEL", "rules:extractor")
        service = MedGuardService(
            Store(), client_from_spec(model), variant=os.environ.get("MEDGUARD_VARIANT", "B4"), fhir=FhirClient.from_env()
        )
    principals = keys if keys is not None else _load_keys()
    limiter = RateLimiter(rate_per_minute or int(os.environ.get("RATE_LIMIT_PER_MIN", 60)))

    app = FastAPI(
        title="MedGuard", version=__version__, description="FHIR-grounded medication summaries with deterministic verification."
    )
    app.state.service = service

    @app.middleware("http")
    async def body_limit(request: Request, call_next):  # type: ignore[no-untyped-def]
        length = request.headers.get("content-length")
        if length and int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "request body too large"}, status_code=413)
        return await call_next(request)

    def principal(x_api_key: str = Header(default="")) -> Principal:
        digest = hashlib.sha256(x_api_key.encode()).hexdigest()
        match = next((p for d, p in principals.items() if hmac.compare_digest(d, digest)), None)
        if not x_api_key or match is None:
            raise HTTPException(401, "invalid or missing API key")
        if not limiter.allow(match.id):
            raise HTTPException(429, "rate limit exceeded")
        return match

    @app.exception_handler(AccessDenied)
    async def _denied(_: Request, exc: AccessDenied) -> JSONResponse:
        log("access_denied", reason=str(exc))
        return JSONResponse({"detail": "forbidden"}, status_code=403)

    @app.exception_handler(NotFound)
    async def _nf(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "not found"}, status_code=404)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "variant": service.variant,
            "model": service.client.model,
            "fhir_server": service.fhir is not None,
        }

    @app.post("/v1/summaries")
    def create_summary(req: SummaryRequest, p: Principal = Depends(principal)) -> dict[str, Any]:
        if len(req.note) > MAX_NOTE_CHARS:
            raise HTTPException(413, f"note longer than {MAX_NOTE_CHARS} characters")
        try:
            return service.summarize(p, req.patient_id, req.bundle, req.note, req.purpose)
        except PatientNotFound as exc:
            raise HTTPException(404, "patient not found on the FHIR server") from exc
        except FhirError as exc:
            log("fhir_error", reason=str(exc))
            raise HTTPException(502, "FHIR server error") from exc
        except BadRequest as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/v1/reviews")
    def reviews(p: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return service.review_queue(p)

    @app.post("/v1/reviews/{claim_id}/decision")
    def decide(claim_id: str, req: DecisionRequest, p: Principal = Depends(principal)) -> dict[str, Any]:
        try:
            return service.decide(p, claim_id, req.action, req.comment)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/v1/audit/verify")
    def audit_verify(p: Principal = Depends(principal)) -> dict[str, Any]:
        return service.verify_audit(p)

    @app.get("/v1/audit")
    def audit(limit: int = 100, p: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return service.audit_log(p, min(max(limit, 1), 1000))

    @app.get("/review", response_class=HTMLResponse)
    def review_ui() -> str:
        return (Path(__file__).parent / "review_ui.html").read_text(encoding="utf-8")

    # --- public demo: synthetic cases, recorded model output, no key -------------
    demo_limiter = RateLimiter(int(os.environ.get("DEMO_RATE_LIMIT_PER_MIN", 30)))

    def demo_guard(request: Request) -> None:
        if os.environ.get("MEDGUARD_DEMO", "1") != "1":
            raise HTTPException(404, "demo disabled")
        client = request.client.host if request.client else "unknown"
        if not demo_limiter.allow(f"demo:{client}"):
            raise HTTPException(429, "rate limit exceeded")

    @app.get("/", response_class=HTMLResponse)
    def demo_page(_: None = Depends(demo_guard)) -> str:
        return (Path(__file__).parent / "demo.html").read_text(encoding="utf-8")

    @app.get("/demo/api/cases")
    def demo_cases(_: None = Depends(demo_guard)) -> list[dict[str, Any]]:
        return demo.list_cases()

    @app.get("/demo/api/run")
    def demo_run(case_id: str, model: str, _: None = Depends(demo_guard)) -> dict[str, Any]:
        try:
            return demo.run_case(case_id, model)
        except KeyError as exc:
            raise HTTPException(404, "unknown case or model") from exc

    return app
