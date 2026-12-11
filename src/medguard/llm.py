"""LLM adapters behind one small interface.

* ``AnthropicClient``      - Anthropic Messages API (httpx, no SDK)
* ``OpenAICompatClient``   - any /v1/chat/completions server: OpenAI, Azure-style
                              gateways, vLLM, Ollama (http://localhost:11434/v1)
* ``RecordingClient``      - wraps a client and writes responses to a cassette
* ``ReplayClient``         - serves responses from a cassette (CI, reproducible evals)
* ``ScriptedClient``       - returns canned responses (unit tests)

Every call returns an ``LLMResponse`` with token usage so cost is tracked per run.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cached: bool = False


class LLMClient(Protocol):
    model: str

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse: ...


def request_key(model: str, system: str, user: str, json_mode: bool) -> str:
    h = hashlib.sha256()
    for part in (model, system, user, str(json_mode)):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class AnthropicClient:
    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None, timeout: float = 60) -> None:
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.base_url = (base_url or os.environ.get("ANTHROPIC_API_URL") or "https://api.anthropic.com").rstrip("/")
        self.http = httpx.Client(timeout=timeout)

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        t0 = time.perf_counter()
        r = _post_with_retry(
            self.http,
            f"{self.base_url}/v1/messages",
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            payload={
                "model": self.model,
                "max_tokens": max_tokens,
                "temperature": 0,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage", {})
        return LLMResponse(
            text, self.model, usage.get("input_tokens", 0), usage.get("output_tokens", 0), time.perf_counter() - t0
        )


class OpenAICompatClient:
    def __init__(
        self,
        model: str,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 120,
        http: httpx.Client | None = None,
        extra: dict | None = None,
        max_tokens: int | None = None,
    ) -> None:
        self.model = model
        self.extra = extra or {}  # provider-specific fields, e.g. {"reasoning_effort": "low"}
        self.max_tokens = max_tokens  # overrides the caller's budget (reasoning models need more)
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self.http = http or httpx.Client(timeout=timeout)

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        t0 = time.perf_counter()
        payload: dict = {
            **self.extra,
            "model": self.model,
            "temperature": 0,
            "max_tokens": self.max_tokens or max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"content-type": "application/json", "accept": "application/json", "user-agent": "medguard-eval/0.1"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        r = _post_with_retry(self.http, f"{self.base_url}/chat/completions", headers=headers, payload=payload)
        try:
            data = r.json()
        except ValueError as exc:
            ctype = r.headers.get("content-type", "?")
            raise RuntimeError(f"non-JSON response: HTTP {r.status_code}, {ctype}, body starts {r.text[:160]!r}") from exc
        text = data["choices"][0]["message"].get("content") or ""
        usage = data.get("usage") or {}
        return LLMResponse(
            text, self.model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), time.perf_counter() - t0
        )


def _post_with_retry(
    http: httpx.Client, url: str, *, headers: dict, payload: dict, attempts: int | None = None
) -> httpx.Response:
    """Retry 429/5xx and transport errors with exponential backoff.

    Defaults (3 attempts, 1 s then 2 s) bound an outage to ~3 s of waiting before
    the pipeline fails closed; see docs/postmortem-001.md.
    """
    attempts = attempts or int(os.environ.get("MEDGUARD_LLM_ATTEMPTS", 3))
    delay = float(os.environ.get("MEDGUARD_LLM_BACKOFF_S", 1.0))
    for i in range(attempts):
        try:
            r = http.post(url, headers=headers, json=payload)
            if r.status_code in (429, 500, 502, 503, 529) and i < attempts - 1:
                time.sleep(delay)
                delay *= 2
                continue
            r.raise_for_status()
            return r
        except httpx.TransportError:
            if i == attempts - 1:
                raise
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")


@dataclass
class RecordingClient:
    inner: LLMClient
    cassette: Path
    model: str = field(init=False)

    def __post_init__(self) -> None:
        self.model = self.inner.model
        self.cassette.parent.mkdir(parents=True, exist_ok=True)

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        resp = self.inner.complete(system, user, json_mode=json_mode, max_tokens=max_tokens)
        rec = {
            "key": request_key(self.model, system, user, json_mode),
            "text": resp.text,
            "model": resp.model,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "latency_s": resp.latency_s,
        }
        with self.cassette.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        return resp


class CassetteClient:
    """Replay a response when the cassette has it; otherwise call the model, wait, record.

    Makes long evaluation runs resumable: a run stopped by a quota limit can be
    started again and only the missing requests reach the model.
    """

    def __init__(self, inner: LLMClient, cassette: Path, sleep_s: float = 0.0) -> None:
        self.inner, self.model, self.cassette, self.sleep_s = inner, inner.model, Path(cassette), sleep_s
        self.cassette.parent.mkdir(parents=True, exist_ok=True)
        self._map: dict[str, dict] = {}
        if self.cassette.exists():
            for line in self.cassette.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self._map[rec["key"]] = rec
        self.calls = 0

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        key = request_key(self.model, system, user, json_mode)
        if key in self._map:
            r = self._map[key]
            return LLMResponse(r["text"], r["model"], r["input_tokens"], r["output_tokens"], r["latency_s"], True)
        resp = self.inner.complete(system, user, json_mode=json_mode, max_tokens=max_tokens)
        self.calls += 1
        rec = {
            "key": key,
            "text": resp.text,
            "model": resp.model,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "latency_s": resp.latency_s,
        }
        self._map[key] = rec
        with self.cassette.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        if self.sleep_s:
            time.sleep(self.sleep_s)
        return resp


class ReplayClient:
    def __init__(self, cassette: Path, model: str) -> None:
        self.model = model
        self._map: dict[str, dict] = {}
        for line in Path(cassette).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                self._map[rec["key"]] = rec

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        rec = self._map.get(request_key(self.model, system, user, json_mode))
        if rec is None:
            raise KeyError("request not in cassette (prompt or input changed since recording)")
        return LLMResponse(rec["text"], rec["model"], rec["input_tokens"], rec["output_tokens"], rec["latency_s"], True)


class ScriptedClient:
    """Test double: ``responder(system, user, json_mode) -> text``."""

    def __init__(self, responder: Callable[[str, str, bool], str], model: str = "scripted") -> None:
        self.responder = responder
        self.model = model

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        return LLMResponse(self.responder(system, user, json_mode), self.model)


def client_from_spec(spec: str) -> LLMClient:
    """'anthropic:claude-sonnet-4-5', 'openai:gpt-4o-mini', 'ollama:llama3.1:8b',
    'openai-compat:http://host:8000/v1|model-name'."""
    provider, _, rest = spec.partition(":")
    if provider == "anthropic":
        return AnthropicClient(rest)
    if provider == "openai":
        return OpenAICompatClient(rest)
    if provider == "ollama":
        return OpenAICompatClient(rest, base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"), api_key="")
    if provider == "rules":
        from medguard.rules_client import RuleBasedClient

        return RuleBasedClient(rest or "extractor")
    if provider == "openai-compat":
        url, _, model = rest.partition("|")
        return OpenAICompatClient(model, base_url=url)
    raise ValueError(f"unknown provider in model spec: {spec}")
