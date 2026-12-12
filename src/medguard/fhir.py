"""FHIR R4 bundle -> ontology objects.

Only the resources needed for medication verification are read:
Patient, MedicationRequest, Condition.
"""

from __future__ import annotations

from typing import Any

from medguard.lexicon import Lexicon
from medguard.ontology import Dose, MedicationRequest, MedStatus, Patient, PatientRecord
from medguard.units import find_doses

_STATUS = {
    "active": MedStatus.ACTIVE,
    "on-hold": MedStatus.STOPPED,  # held = not currently taken
    "stopped": MedStatus.STOPPED,
    "completed": MedStatus.STOPPED,
    "cancelled": MedStatus.STOPPED,
    "entered-in-error": MedStatus.STOPPED,
}

_PERIOD_DAYS = {"h": 1 / 24, "d": 1.0, "wk": 7.0, "mo": 30.0}


def _ref_id(ref: str | None) -> str | None:
    if not ref:
        return None
    return ref.split("/")[-1].replace("urn:uuid:", "")


def _med_display(res: dict[str, Any]) -> str:
    cc = res.get("medicationCodeableConcept") or {}
    if cc.get("text"):
        return str(cc["text"])
    for coding in cc.get("coding", []):
        if coding.get("display"):
            return str(coding["display"])
    return ""


_COUNT_UNITS = {
    "tablet",
    "tablets",
    "tab",
    "tabs",
    "capsule",
    "capsules",
    "cap",
    "caps",
    "{tbl}",
    "{cap}",
    # German
    "tablette",
    "tabletten",
    "kapsel",
    "kapseln",
    "stück",
    "st",
}


def _dose(dosage: dict[str, Any], display: str) -> Dose | None:
    """Dose as an amount. '1 tablet' of 'metformin 500 MG Oral Tablet' -> 500 mg.

    Count units are converted only for single-ingredient products whose display
    names exactly one strength; otherwise the raw count is kept (and later
    fails dimension checks, which routes the claim to review).
    """
    for dr in dosage.get("doseAndRate", []):
        q = dr.get("doseQuantity")
        if q and q.get("value") is not None:
            unit = str(q.get("unit") or q.get("code") or "")
            if unit.lower() in _COUNT_UNITS:
                strengths = find_doses(display)
                if len(strengths) == 1:
                    value, s_unit, _, _ = strengths[0]
                    return Dose(value=float(q["value"]) * value, unit=s_unit)
            return Dose(value=float(q["value"]), unit=unit)
    return None


def _ingredient_doses(display: str, dose: Dose | None, count: float | None, lexicon: Lexicon) -> dict[str, Dose]:
    """Split 'A 20 MG / B 12.5 MG Oral Tablet' into per-ingredient amounts."""
    out: dict[str, Dose] = {}
    parts = display.split(" / ")
    for part in parts:
        ids = lexicon.resolve(part)
        strengths = find_doses(part)
        if len(ids) == 1 and len(strengths) == 1:
            value, unit, _, _ = strengths[0]
            if count is not None:
                out[ids[0]] = Dose(value=value * count, unit=unit)
            elif len(parts) == 1 and dose is not None:
                out[ids[0]] = dose
    return out


def _count(dosage: dict[str, Any]) -> float | None:
    for dr in dosage.get("doseAndRate", []):
        q = dr.get("doseQuantity") or {}
        if str(q.get("unit") or q.get("code") or "").lower() in _COUNT_UNITS and q.get("value") is not None:
            return float(q["value"])
    return None


def _freq_per_day(dosage: dict[str, Any]) -> float | None:
    rep = (dosage.get("timing") or {}).get("repeat") or {}
    freq, period, unit = rep.get("frequency"), rep.get("period"), rep.get("periodUnit")
    if freq and period and unit in _PERIOD_DAYS:
        return float(freq) / (float(period) * _PERIOD_DAYS[unit])
    return None


def _route(dosage: dict[str, Any]) -> str | None:
    route = dosage.get("route") or {}
    if route.get("text"):
        return str(route["text"]).lower()
    for coding in route.get("coding", []):
        if coding.get("display"):
            return str(coding["display"]).lower()
    return None


def parse_bundle(bundle: dict[str, Any], lexicon: Lexicon) -> dict[str, PatientRecord]:
    """Return one PatientRecord per Patient resource in the bundle."""
    resources = [e.get("resource", {}) for e in bundle.get("entry", [])]
    records: dict[str, PatientRecord] = {}
    for res in resources:
        if res.get("resourceType") == "Patient":
            name = None
            if res.get("name"):
                n = res["name"][0]
                name = " ".join([*n.get("given", []), n.get("family", "")]).strip() or None
            records[res["id"]] = PatientRecord(patient=Patient(id=res["id"], display_name=name))
    for res in resources:
        rtype = res.get("resourceType")
        pid = _ref_id((res.get("subject") or {}).get("reference"))
        if pid not in records:
            continue
        if rtype == "MedicationRequest":
            display = _med_display(res)
            dosage = (res.get("dosageInstruction") or [{}])[0]
            dose = _dose(dosage, display)
            records[pid].medication_requests.append(
                MedicationRequest(
                    id=res.get("id", ""),
                    patient_id=pid,
                    display=display,
                    ingredient_ids=list(lexicon.resolve(display)),
                    status=_STATUS.get(res.get("status", ""), MedStatus.UNKNOWN),
                    dose=dose,
                    ingredient_doses=_ingredient_doses(display, dose, _count(dosage), lexicon),
                    route=_route(dosage),
                    frequency_per_day=_freq_per_day(dosage),
                )
            )
        elif rtype == "Condition":
            text = (res.get("code") or {}).get("text")
            if text:
                records[pid].conditions.append(text)
    return records
