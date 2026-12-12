"""Read a patient's record from a FHIR R4 server (EHR integration).

The service asks the server only for what verification needs, for one patient:
the Patient, their MedicationRequests and Conditions (minimum necessary, GDPR
Art. 5(1)(c)). The result is a collection Bundle, so the same `parse_bundle`
code handles a record sent in the request and a record read from the EHR.

Safety rules (OWASP LLM / API):
  * the server address comes from configuration, never from a request;
  * patient ids must match the FHIR id grammar, so they cannot change the path;
  * paging links are followed only on the configured server (no SSRF);
  * bounded: timeout, page count and total resources are capped.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")  # FHIR R4 id datatype
SEARCH_TYPES = ("MedicationRequest", "Condition")


class FhirError(RuntimeError):
    """The FHIR server could not give a usable answer."""


class PatientNotFound(FhirError):
    pass


class FhirClient:
    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_s: float = 10.0,
        page_size: int = 100,
        max_pages: int = 20,
        max_resources: int = 2000,
        allow_http: bool = False,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parts = urlsplit(base_url)
        if parts.scheme not in ("https", "http") or not parts.netloc:
            raise ValueError("FHIR base URL must be an absolute http(s) URL")
        if parts.scheme == "http" and not allow_http and parts.hostname not in ("localhost", "127.0.0.1"):
            raise ValueError("plain http is allowed only for localhost (or FHIR_ALLOW_HTTP=1 inside a private network)")
        self.base_url = base_url.rstrip("/")
        self._origin = (parts.scheme, parts.netloc)
        self.page_size, self.max_pages, self.max_resources = page_size, max_pages, max_resources
        headers = {"Accept": "application/fhir+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(timeout=timeout_s, headers=headers, transport=transport, follow_redirects=False)

    @classmethod
    def from_env(cls) -> FhirClient | None:
        url = os.environ.get("FHIR_BASE_URL", "").strip()
        if not url:
            return None
        return cls(
            url,
            token=os.environ.get("FHIR_TOKEN") or None,
            timeout_s=float(os.environ.get("FHIR_TIMEOUT_S", 10)),
            allow_http=os.environ.get("FHIR_ALLOW_HTTP") == "1",
        )

    # ------------------------------------------------------------------
    def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc) != self._origin:
            raise FhirError("FHIR server returned a link to another host; refused")
        try:
            resp = self._http.get(url, params=params)
        except httpx.HTTPError as exc:
            raise FhirError(f"FHIR server unreachable: {type(exc).__name__}") from exc
        if resp.status_code in (404, 410):
            raise PatientNotFound("resource not found on FHIR server")
        if resp.status_code != 200:
            raise FhirError(f"FHIR server answered HTTP {resp.status_code}")
        data = resp.json()
        if not isinstance(data, dict):
            raise FhirError("FHIR server answered with a non-object body")
        return data

    def _search(self, rtype: str, patient_id: str) -> list[dict[str, Any]]:
        url: str | None = f"{self.base_url}/{rtype}"
        params: dict[str, Any] | None = {"subject": f"Patient/{patient_id}", "_count": self.page_size}
        out: list[dict[str, Any]] = []
        for _ in range(self.max_pages):
            assert url is not None
            page = self._get(url, params)
            for e in page.get("entry", []):
                res = e.get("resource") or {}
                if res.get("resourceType") == rtype:
                    out.append(res)
            if len(out) > self.max_resources:
                raise FhirError(f"more than {self.max_resources} {rtype} resources for one patient")
            url = next((link.get("url") for link in page.get("link", []) if link.get("relation") == "next"), None)
            params = None
            if not url:
                return out
        raise FhirError(f"{rtype} search for one patient exceeded {self.max_pages} pages")

    def patient_bundle(self, patient_id: str) -> dict[str, Any]:
        """Patient + MedicationRequests + Conditions as a collection Bundle."""
        if not FHIR_ID.match(patient_id):
            raise ValueError("patient_id is not a valid FHIR id")
        patient = self._get(f"{self.base_url}/Patient/{patient_id}")
        if patient.get("resourceType") != "Patient" or patient.get("id") != patient_id:
            raise FhirError("FHIR server returned a different resource than the Patient asked for")
        resources = [patient]
        for rtype in SEARCH_TYPES:
            for res in self._search(rtype, patient_id):
                ref = ((res.get("subject") or {}).get("reference") or "").split("/_history")[0]
                if ref.split("/")[-2:] == ["Patient", patient_id]:  # keep only this patient's resources
                    resources.append(res)
        return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]}

    # ------------------------------------------------------------------
    def upload(self, bundle: dict[str, Any]) -> int:
        """Store a bundle's resources with their own ids (transaction of PUTs). For loading test data."""
        entries = []
        for e in bundle.get("entry", []):
            res = e.get("resource") or {}
            if not res.get("resourceType") or not FHIR_ID.match(str(res.get("id", ""))):
                raise ValueError("every resource needs a type and a valid id")
            entries.append({"resource": res, "request": {"method": "PUT", "url": f"{res['resourceType']}/{res['id']}"}})
        tx = {"resourceType": "Bundle", "type": "transaction", "entry": entries}
        try:
            resp = self._http.post(self.base_url, json=tx, headers={"Content-Type": "application/fhir+json"})
        except httpx.HTTPError as exc:
            raise FhirError(f"FHIR server unreachable: {type(exc).__name__}") from exc
        if resp.status_code not in (200, 201):
            raise FhirError(f"transaction failed: HTTP {resp.status_code}: {resp.text[:300]}")
        return len(entries)

    def close(self) -> None:
        self._http.close()
