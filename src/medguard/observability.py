"""Structured JSON logs + optional Langfuse tracing.

Langfuse is enabled when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set
and the `langfuse` package is installed. Every payload passes through the PII
redactor (Langfuse `mask` hook), so raw note text never leaves the service.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
import time
from collections.abc import Iterator
from typing import Any

from medguard.redact import redact

_LOG = logging.getLogger("medguard")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": round(record.created, 3), "level": record.levelname, "msg": record.getMessage()}
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, default=str)


def setup_logging(level: str | None = None) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    _LOG.handlers[:] = [handler]
    _LOG.setLevel(level or os.environ.get("LOG_LEVEL", "INFO"))
    _LOG.propagate = False


def log(msg: str, **fields: Any) -> None:
    safe = {k: (redact(v) if isinstance(v, str) else v) for k, v in fields.items()}
    _LOG.info(msg, extra={"fields": safe})


def _mask(*, data: Any, **_: Any) -> Any:
    if isinstance(data, str):
        return redact(data)
    if isinstance(data, dict):
        return {k: _mask(data=v) for k, v in data.items()}
    if isinstance(data, list):
        return [_mask(data=v) for v in data]
    return data


class Tracer:
    def __init__(self) -> None:
        self._lf = None
        if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
            try:
                from langfuse import Langfuse

                self._lf = Langfuse(mask=_mask)
            except Exception as exc:  # pragma: no cover - depends on env
                log("langfuse_disabled", error=str(exc))

    @property
    def enabled(self) -> bool:
        return self._lf is not None

    @contextlib.contextmanager
    def span(self, name: str, **metadata: Any) -> Iterator[dict[str, Any]]:
        """Yields a dict; put 'output' / extra metadata in it before the block ends."""
        out: dict[str, Any] = {}
        t0 = time.perf_counter()
        if self._lf is None:
            try:
                yield out
            finally:
                log(
                    "span",
                    name=name,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                    **metadata,
                    **out.get("metadata", {}),
                )
            return
        with self._lf.start_as_current_observation(name=name, as_type="span", metadata=metadata) as obs:
            try:
                yield out
            finally:
                obs.update(output=out.get("output"), metadata={**metadata, **out.get("metadata", {})})
                log("span", name=name, duration_ms=round((time.perf_counter() - t0) * 1000, 1))

    def flush(self) -> None:
        if self._lf is not None:
            self._lf.flush()
