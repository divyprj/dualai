"""Lightweight HTTP transport using stdlib urllib for Ollama and OpenAI-compatible APIs."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from dualai.core.prompt_builder import build_prompt_text
from dualai.protocol.errors import SecurityViolationError
from dualai.protocol.models import (
    AgentAvailability,
    AgentKind,
    AgentRecord,
    Capability,
    ErrorDetail,
    RequestEnvelope,
    RequestStatus,
    ResponseEnvelope,
    utc_now,
)
from dualai.security.guard import redact_secrets
from dualai.transports.base import AgentTransport


def _validate_http_url(url: str) -> str:
    """Enforce strictly http/https URL schemes to prevent file:// or custom scheme access."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SecurityViolationError(
            f"Unsupported URL {url!r}: only http:// and https:// endpoints are permitted."
        )
    return url


class HttpAgentTransport(AgentTransport):
    """Connects to OpenAI-compatible HTTP endpoints or local Ollama servers via stdlib."""

    def __init__(
        self,
        agent_id: str,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key_env: str | None = None,
        api_style: str = "openai",
        extra_headers: dict[str, str] | None = None,
        probe_timeout: float = 0.5,
        auto_select_model: bool = False,
    ) -> None:
        self.agent_id = agent_id
        self.name = name
        self.base_url = _validate_http_url(base_url.rstrip("/"))
        self.model = model
        self.api_key_env = api_key_env
        self.api_style = api_style
        self.extra_headers = extra_headers or {}
        self.probe_timeout = probe_timeout
        self.auto_select_model = auto_select_model

    def _get_api_key(self) -> str | None:
        if not self.api_key_env:
            return None
        val = os.environ.get(self.api_key_env, "").strip()
        return val or None

    def _fetch_ollama_models(self) -> list[str]:
        """Fetch installed model names from Ollama `/api/tags`."""
        url = _validate_http_url(f"{self.base_url}/api/tags")
        req = urllib.request.Request(url, method="GET")  # noqa: S310
        with urllib.request.urlopen(req, timeout=self.probe_timeout) as resp:  # noqa: S310
            status_code = getattr(resp, "status", 200)
            if not (200 <= status_code < 400):
                raise urllib.error.HTTPError(
                    url, status_code, "Ollama tags request failed", resp.headers, None
                )
            raw = resp.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
        models = parsed.get("models") if isinstance(parsed, dict) else None
        if not isinstance(models, list):
            return []
        names: list[str] = []
        for entry in models:
            if isinstance(entry, dict):
                name = entry.get("name")
                if isinstance(name, str) and name.strip():
                    names.append(name.strip())
        return names

    def _resolve_ollama_model(
        self,
        installed_models: list[str] | None = None,
    ) -> tuple[str, list[str]]:
        """Return the model to invoke on Ollama and the discovered installed model list."""
        installed = self._fetch_ollama_models() if installed_models is None else installed_models
        if not self.auto_select_model or not installed:
            return self.model, installed
        if self.model in installed:
            return self.model, installed
        if f"{self.model}:latest" in installed:
            return f"{self.model}:latest", installed
        chat_candidates = [m for m in installed if "embed" not in m.lower()]
        chosen = chat_candidates[0] if chat_candidates else installed[0]
        return chosen, installed

    def probe(self) -> AgentRecord:
        now = utc_now()
        if self.api_key_env and not self._get_api_key():
            return AgentRecord(
                agent_id=self.agent_id,
                name=self.name,
                kind=AgentKind.HTTP,
                environment="http",
                status=AgentAvailability.UNAVAILABLE,
                protocols=["http-json"],
                capabilities=[Capability.CHAT, Capability.CODE_REVIEW, Capability.RESEARCH],
                config_detected=True,
                last_verified_at=now,
                notes=f"Environment variable '{self.api_key_env}' is not set.",
            )

        if self.api_style == "ollama":
            try:
                active_model, installed = self._resolve_ollama_model()
                if self.auto_select_model and not installed:
                    return AgentRecord(
                        agent_id=self.agent_id,
                        name=self.name,
                        kind=AgentKind.HTTP,
                        environment="http-local",
                        status=AgentAvailability.UNAVAILABLE,
                        protocols=["ollama-http"],
                        capabilities=[Capability.CHAT, Capability.CODE_REVIEW, Capability.RESEARCH],
                        config_detected=True,
                        last_seen_at=now,
                        last_verified_at=now,
                        notes=(
                            f"Ollama reachable at {self.base_url}, but no models are installed "
                            f"(run 'ollama pull <model>')."
                        ),
                    )
                return AgentRecord(
                    agent_id=self.agent_id,
                    name=self.name,
                    kind=AgentKind.HTTP,
                    environment="http-local",
                    status=AgentAvailability.ACTIVELY_RESPONSIVE,
                    protocols=["ollama-http"],
                    capabilities=[Capability.CHAT, Capability.CODE_REVIEW, Capability.RESEARCH],
                    config_detected=True,
                    last_seen_at=now,
                    last_verified_at=now,
                    notes=f"Ollama reachable at {self.base_url} (model={active_model}).",
                    metadata={"model": active_model, "installed_models": installed},
                )
            except (urllib.error.URLError, TimeoutError, OSError):
                return AgentRecord(
                    agent_id=self.agent_id,
                    name=self.name,
                    kind=AgentKind.HTTP,
                    environment="http-local",
                    status=AgentAvailability.UNAVAILABLE,
                    protocols=["ollama-http"],
                    capabilities=[Capability.CHAT, Capability.CODE_REVIEW, Capability.RESEARCH],
                    config_detected=False,
                    last_verified_at=now,
                    notes=f"Ollama server not reachable at {self.base_url}.",
                )

        return AgentRecord(
            agent_id=self.agent_id,
            name=self.name,
            kind=AgentKind.HTTP,
            environment="http",
            status=AgentAvailability.AVAILABLE,
            protocols=["http-json"],
            capabilities=[Capability.CHAT, Capability.CODE_REVIEW, Capability.RESEARCH],
            config_detected=True,
            last_verified_at=now,
            notes=f"Configured HTTP endpoint {self.base_url} (model={self.model}).",
        )

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        start = time.monotonic()
        api_key = self._get_api_key()
        if self.api_key_env and not api_key:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="missing_credentials",
                    message=f"Required environment variable '{self.api_key_env}' is not set.",
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        prompt_text = build_prompt_text(request)
        headers: dict[str, str] = {"Content-Type": "application/json", **self.extra_headers}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        if self.api_style == "ollama":
            target_model = self.model
            if self.auto_select_model:
                try:
                    target_model, installed = self._resolve_ollama_model()
                except (urllib.error.URLError, TimeoutError, OSError):
                    installed = [self.model]
                if not installed:
                    return ResponseEnvelope(
                        request_id=request.request_id,
                        responder_agent=self.agent_id,
                        status=RequestStatus.FAILED,
                        content="",
                        conversation_id=request.conversation_id,
                        error=ErrorDetail(
                            code="model_not_installed",
                            message=(
                                f"Ollama at {self.base_url} has no installed models "
                                "(run 'ollama pull <model>')."
                            ),
                            retryable=False,
                        ),
                        latency_ms=int((time.monotonic() - start) * 1000),
                    )
            endpoint = _validate_http_url(f"{self.base_url}/api/chat")
            payload: dict[str, Any] = {
                "model": target_model,
                "messages": [{"role": "user", "content": prompt_text}],
                "stream": False,
            }
        else:
            endpoint = _validate_http_url(f"{self.base_url}/chat/completions")
            payload = {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt_text}],
            }

        body_bytes = json.dumps(payload).encode("utf-8")
        http_req = urllib.request.Request(  # noqa: S310
            endpoint,
            data=body_bytes,
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(http_req, timeout=request.timeout_seconds) as resp:  # noqa: S310
                raw_body = resp.read().decode("utf-8", errors="replace")
        except TimeoutError:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.TIMED_OUT,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="request_timeout",
                    message=(
                        f"HTTP request to '{self.agent_id}' timed out "
                        f"after {request.timeout_seconds}s."
                    ),
                    retryable=True,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        except urllib.error.HTTPError as exc:
            detail = redact_secrets(exc.read().decode("utf-8", errors="replace")[:400])
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code=f"http_{exc.code}",
                    message=f"HTTP {exc.code} from '{self.agent_id}': {detail}",
                    retryable=exc.code >= 500 or exc.code == 429,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        except (urllib.error.URLError, OSError) as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="http_connection_error",
                    message=redact_secrets(str(exc)),
                    retryable=True,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        latency_ms = int((time.monotonic() - start) * 1000)
        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="invalid_json_response",
                    message=f"Invalid JSON from '{self.agent_id}': {exc}",
                    retryable=False,
                ),
                latency_ms=latency_ms,
            )

        text = self._extract_text(parsed)
        if not text:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="empty_response",
                    message=f"HTTP endpoint '{self.agent_id}' returned no message content.",
                    retryable=False,
                ),
                latency_ms=latency_ms,
            )

        return ResponseEnvelope(
            request_id=request.request_id,
            responder_agent=self.agent_id,
            status=RequestStatus.COMPLETED,
            content=text,
            format="markdown",
            conversation_id=request.conversation_id,
            latency_ms=latency_ms,
        )

    def _extract_text(self, parsed: Any) -> str:
        if not isinstance(parsed, dict):
            return ""
        if self.api_style == "ollama":
            msg = parsed.get("message")
            if isinstance(msg, dict):
                content = msg.get("content")
                if isinstance(content, str):
                    return content.strip()
            resp_text = parsed.get("response")
            if isinstance(resp_text, str):
                return resp_text.strip()
        choices = parsed.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                msg = first.get("message")
                if isinstance(msg, dict):
                    content = msg.get("content")
                    if isinstance(content, str):
                        return content.strip()
                choice_text = first.get("text")
                if isinstance(choice_text, str):
                    return choice_text.strip()
        return ""
