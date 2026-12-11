"""PII redaction for logs, traces and stored claim evidence.

Regex-based by default (emails, phone numbers, dates, insurance/ID numbers)
plus exact removal of names known from the FHIR Patient resource. If
Microsoft Presidio is installed (`pip install medguard[presidio]`), its
analyzer runs as an extra pass.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?){2,4}\d{3,}(?!\w)")),
    ("DATE", re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b")),
    ("ID", re.compile(r"\b(?:[A-Z]{1,4}-)?\d{8,12}\b")),
]


def redact(text: str, known_names: Iterable[str] = ()) -> str:
    if not text:
        return text
    out = text
    for name in sorted({n for n in known_names if n and len(n) > 2}, key=len, reverse=True):
        out = re.sub(re.escape(name), "[NAME]", out, flags=re.IGNORECASE)
    for label, pat in _PATTERNS:
        out = pat.sub(f"[{label}]", out)
    out = _presidio(out)
    return out


_PRESIDIO: tuple[Any, Any] | None = None


def _presidio(text: str) -> str:  # pragma: no cover - optional dependency
    global _PRESIDIO
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine
    except ImportError:
        return text
    if _PRESIDIO is None:
        _PRESIDIO = (AnalyzerEngine(), AnonymizerEngine())
    analyzer, anonymizer = _PRESIDIO
    results = analyzer.analyze(text=text, language="en", entities=["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "LOCATION"])
    return str(anonymizer.anonymize(text=text, analyzer_results=results).text)


def contains_pii(text: str, known_values: Iterable[str]) -> list[str]:
    return [v for v in known_values if v and v in text]
