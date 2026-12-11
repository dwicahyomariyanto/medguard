"""Dose units: parsing, dimension checks and conversion.

Mass doses are converted to milligrams before any comparison, so a
50 mcg vs 50 mg mismatch (a 1000x error) is detected as a value conflict
rather than slipping through a string comparison.
"""

from __future__ import annotations

import re

_MASS_TO_MG = {
    "g": 1000.0,
    "gram": 1000.0,
    "grams": 1000.0,
    "mg": 1.0,
    "milligram": 1.0,
    "milligrams": 1.0,
    "mcg": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "ug": 0.001,
    "microgram": 0.001,
    "micrograms": 0.001,
    "ng": 0.000001,
}
_UNIT_DIM = {
    "unit": 1.0,
    "units": 1.0,
    "u": 1.0,
    "iu": 1.0,
    "[iu]": 1.0,
    # German: Internationale Einheiten / Einheiten
    "i.e": 1.0,
    "ie": 1.0,
    "i. e": 1.0,
    "einheit": 1.0,
    "einheiten": 1.0,
}


_CANON = {
    "g": "g",
    "gram": "g",
    "grams": "g",
    "mg": "mg",
    "milligram": "mg",
    "milligrams": "mg",
    "mcg": "mcg",
    "µg": "mcg",
    "μg": "mcg",
    "ug": "mcg",
    "microgram": "mcg",
    "micrograms": "mcg",
    "ng": "ng",
}


def normalize_unit(unit: str | None) -> str | None:
    """Spelling-level normalisation ('µg' -> 'mcg', 'Units' -> 'unit')."""
    if unit is None:
        return None
    u = unit.strip().lower().rstrip(".")
    if u in _CANON:
        return _CANON[u]
    if u in _UNIT_DIM:
        return "unit"
    return u


def dimension(unit: str | None) -> str | None:
    if unit is None:
        return None
    u = unit.strip().lower().rstrip(".")
    if u in _MASS_TO_MG:
        return "mass"
    if u in _UNIT_DIM:
        return "unit"
    return None


def to_canonical(value: float, unit: str | None) -> tuple[float, str] | None:
    """Return (value, canonical_unit) with mass in mg; None if unknown unit."""
    if unit is None:
        return None
    u = unit.strip().lower().rstrip(".")
    if u in _MASS_TO_MG:
        return value * _MASS_TO_MG[u], "mg"
    if u in _UNIT_DIM:
        return value, "unit"
    return None


def same_amount(a: tuple[float, str] | None, b: tuple[float, str] | None, rel_tol: float = 0.01) -> bool:
    if a is None or b is None or a[1] != b[1]:
        return False
    if a[0] == b[0]:
        return True
    return abs(a[0] - b[0]) <= rel_tol * max(abs(a[0]), abs(b[0]))


_DOSE_RE = re.compile(
    r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>mcg|µg|μg|ug|mg|g|units?|iu|u|i\.\s?e\.|ie|einheiten)(?![A-Za-zÄÖÜäöüß])",
    re.IGNORECASE,
)


def find_doses(text: str) -> list[tuple[float, str, int, int]]:
    """Find dose expressions like '50 mcg' or '10mg' -> (value, unit, start, end)."""
    out = []
    for m in _DOSE_RE.finditer(text):
        value = float(m.group("value").replace(",", "."))
        out.append((value, normalize_unit(m.group("unit")) or m.group("unit"), m.start(), m.end()))
    return out


# --------------------------------------------------------------------------
# Frequency
# --------------------------------------------------------------------------

_FREQ = [
    (r"\b(q\.?d\.?|once (a |per )?day|once daily|daily|every day|qam|q\.?am|qhs|at bedtime|nightly|every morning)\b", 1.0),
    (r"\b(b\.?i\.?d\.?|twice (a |per )?day|twice daily|every 12 ?h(ours)?|q12h)\b", 2.0),
    (r"\b(t\.?i\.?d\.?|three times (a |per )?day|three times daily|every 8 ?h(ours)?|q8h)\b", 3.0),
    (r"\b(q\.?i\.?d\.?|four times (a |per )?day|four times daily|every 6 ?h(ours)?|q6h)\b", 4.0),
    (r"\b(weekly|once (a |per )?week|every week|qweek|q\.?wk)\b", 1.0 / 7.0),
    # German
    (r"(?:\b1\s?x\s?(?:/\s?|pro |in der )woche\b|\bwöchentlich\b|\b1\s?x\s?wö\.?)", 1.0 / 7.0),
    (r"(?:\b2\s?x\s?(?:tgl\.?|täglich)|\bzweimal (?:täglich|tgl))", 2.0),
    (r"(?:\b3\s?x\s?(?:tgl\.?|täglich)|\bdreimal (?:täglich|tgl))", 3.0),
    (r"(?:\b4\s?x\s?(?:tgl\.?|täglich)|\bviermal (?:täglich|tgl))", 4.0),
    (r"(?:\b1\s?x\s?(?:tgl\.?|täglich)|\beinmal (?:täglich|tgl)|\btäglich\b|\bmorgens\b|\babends\b|\bzur nacht\b)", 1.0),
]

# German dosing schedule: morning-noon-evening[-night], e.g. "1-0-1", "½-0-½", "0-0-1", "1-1-1-1".
_SCHEDULE = re.compile(r"(?<![\d.,/-])((?:[0-4]|½|1/2)(?:\s?-\s?(?:[0-4]|½|1/2)){2,3})(?![\d.,/-])")


def _schedule_per_day(text: str) -> tuple[float, str] | None:
    m = _SCHEDULE.search(text)
    if not m:
        return None
    parts = [p.strip() for p in m.group(1).split("-")]
    total = sum(0.5 if p in ("½", "1/2") else float(p) for p in parts)
    return (total, m.group(1)) if total > 0 else None


def frequency_per_day(text: str | None) -> float | None:
    if not text:
        return None
    t = text.lower()
    sched = _schedule_per_day(t)
    if sched:
        return sched[0]
    for pattern, per_day in _FREQ:
        if re.search(pattern, t):
            return per_day
    return None


def frequency_phrase(text: str | None) -> str | None:
    """The frequency words themselves ('bid', 'once daily'), or None."""
    if not text:
        return None
    sched = _schedule_per_day(text)
    if sched:
        return sched[1]
    for pattern, _ in _FREQ:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(0)
    return None
