"""Minimal FHIR R4 resource builders for synthetic test data."""

from __future__ import annotations

from typing import Any

UCUM = "http://unitsofmeasure.org"
_PERIOD = {1.0: (1, 1, "d"), 2.0: (2, 1, "d"), 3.0: (3, 1, "d"), 4.0: (4, 1, "d"), 1 / 7: (1, 1, "wk")}


def patient(pid: str, given: str, family: str, gender: str, birth_date: str) -> dict[str, Any]:
    return {
        "resourceType": "Patient",
        "id": pid,
        "name": [{"use": "official", "given": [given], "family": family}],
        "gender": gender,
        "birthDate": birth_date,
    }


def condition(cid: str, pid: str, text: str) -> dict[str, Any]:
    return {
        "resourceType": "Condition",
        "id": cid,
        "subject": {"reference": f"Patient/{pid}"},
        "clinicalStatus": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": "active"}]},
        "code": {"text": text},
    }


def medication_request(
    mid: str,
    pid: str,
    display: str,
    *,
    status: str = "active",
    dose_value: float | None = None,
    dose_unit: str | None = None,
    per_day: float | None = None,
    route: str = "oral",
    as_needed: bool = False,
) -> dict[str, Any]:
    dosage: dict[str, Any] = {"route": {"text": route}}
    if dose_value is not None and dose_unit:
        dosage["doseAndRate"] = [{"doseQuantity": {"value": dose_value, "unit": dose_unit, "system": UCUM}}]
    if per_day is not None:
        f, p, u = _PERIOD.get(per_day, (1, 1, "d"))
        dosage["timing"] = {"repeat": {"frequency": f, "period": p, "periodUnit": u}}
    if as_needed:
        dosage["asNeededBoolean"] = True
    return {
        "resourceType": "MedicationRequest",
        "id": mid,
        "status": status,
        "intent": "order",
        "subject": {"reference": f"Patient/{pid}"},
        "medicationCodeableConcept": {"text": display},
        "dosageInstruction": [dosage],
    }


def bundle(resources: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [{"fullUrl": f"urn:uuid:{r['id']}", "resource": r} for r in resources],
    }
