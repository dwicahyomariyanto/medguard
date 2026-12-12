"""A minimal in-memory FHIR R4 server for tests and offline runs (httpx transport).

Supports what MedGuard uses: transaction Bundles of PUTs, read Patient/<id>,
search <type>?subject=Patient/<id>&_count=N with absolute `next` links.
`foreign_next=True` makes it return a paging link to another host (SSRF test).
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx


class FakeFhirServer:
    def __init__(self, base_url: str = "http://localhost:8080/fhir", foreign_next: bool = False) -> None:
        self.base_url = base_url.rstrip("/")
        self.store: dict[tuple[str, str], dict[str, Any]] = {}
        self.foreign_next = foreign_next
        self.requests: list[str] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _json(self, status: int, body: dict[str, Any]) -> httpx.Response:
        return httpx.Response(status, content=json.dumps(body), headers={"Content-Type": "application/fhir+json"})

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(f"{request.method} {request.url}")
        path = request.url.path[len(urlsplit(self.base_url).path) :].strip("/")
        if request.method == "POST" and path == "":
            tx = json.loads(request.content)
            for e in tx.get("entry", []):
                res = e["resource"]
                self.store[(res["resourceType"], res["id"])] = res
            return self._json(200, {"resourceType": "Bundle", "type": "transaction-response"})
        if request.method != "GET":
            return self._json(405, {"resourceType": "OperationOutcome"})
        parts = path.split("/")
        if len(parts) == 2:
            res = self.store.get((parts[0], parts[1]))
            return self._json(200, res) if res else self._json(404, {"resourceType": "OperationOutcome"})
        q = parse_qs(request.url.query.decode())
        subject = q.get("subject", [""])[0]
        count = int(q.get("_count", ["100"])[0])
        offset = int(q.get("_offset", ["0"])[0])
        hits = [
            r
            for (t, _), r in sorted(self.store.items())
            if t == parts[0] and (r.get("subject") or {}).get("reference") == subject
        ]
        page = hits[offset : offset + count]
        body: dict[str, Any] = {"resourceType": "Bundle", "type": "searchset", "total": len(hits)}
        body["entry"] = [{"resource": r, "search": {"mode": "match"}} for r in page]
        if offset + count < len(hits):
            host = "http://evil.example" if self.foreign_next else self.base_url
            body["link"] = [
                {"relation": "next", "url": f"{host}/{parts[0]}?subject={subject}&_count={count}&_offset={offset + count}"}
            ]
        return self._json(200, body)
