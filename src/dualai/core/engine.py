"""Universal DualAI core engine for agent discovery, routing, execution, and state tracking."""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from dualai.config.paths import DualAIPaths, resolve_paths
from dualai.config.settings import DualAIConfig
from dualai.integrations.registry import default_registry
from dualai.protocol.errors import (
    AgentNotFoundError,
    AgentUnavailableError,
    InvalidStateTransitionError,
    ProtocolValidationError,
    RequestNotFoundError,
    SecurityViolationError,
)
from dualai.protocol.models import (
    TERMINAL_STATUSES,
    AgentAvailability,
    AgentKind,
    AgentRecord,
    AttachmentRef,
    Capability,
    ComparisonResult,
    ContextItem,
    ConversationRef,
    ErrorDetail,
    RequestEnvelope,
    RequestMode,
    RequestStatus,
    ResponseEnvelope,
    new_conversation_id,
    utc_now,
)
from dualai.security.guard import redact_secrets, sanitize_identifier, validate_attachment_path
from dualai.storage.store import StateStore
from dualai.transports.base import AgentTransport
from dualai.transports.chatgpt_web import ChatGPTWebTransport
from dualai.transports.cli_agent import BUILTIN_CLI_SPECS, CliAgentSpec, CliAgentTransport
from dualai.transports.http_agent import HttpAgentTransport
from dualai.transports.mailbox import MailboxTransport
from dualai.transports.mock import MockTransport

_BUILTIN_RELAY_AGENTS: tuple[tuple[str, str, str], ...] = (
    ("antigravity", "Google Antigravity", "ide"),
    ("cursor", "Cursor", "ide"),
    ("windsurf", "Windsurf", "ide"),
    ("claude-desktop", "Claude Desktop", "desktop"),
    ("vscode-copilot", "VS Code / GitHub Copilot", "ide"),
    ("cline", "Cline", "extension"),
    ("roo-code", "Roo Code", "extension"),
    ("continue", "Continue", "extension"),
)


class DualAIEngine:
    """Central coordination core routing requests across heterogeneous AI agent backends."""

    def __init__(
        self,
        *,
        config: DualAIConfig | None = None,
        paths: DualAIPaths | None = None,
        base_dir: Path | str | None = None,
        register_defaults: bool = True,
    ) -> None:
        self.paths = paths or resolve_paths(base_dir=base_dir)
        self.config = config or DualAIConfig.load(paths=self.paths)
        self.store = StateStore(self.paths.state_dir)
        self._transports: dict[str, AgentTransport] = {}
        self._bg_threads: list[threading.Thread] = []
        self._lock = threading.RLock()

        if register_defaults:
            self._register_builtin_transports()

    def _register_builtin_transports(self) -> None:
        builtin_cli_map = {spec.agent_id: spec for spec in BUILTIN_CLI_SPECS}
        opencode_model = os.environ.get("OPENCODE_MODEL", "").strip()

        for spec in BUILTIN_CLI_SPECS:
            resolved_spec = spec
            if spec.agent_id == "opencode" and opencode_model:
                resolved_spec = CliAgentSpec(
                    agent_id=spec.agent_id,
                    name=spec.name,
                    executable=spec.executable,
                    base_args=(*spec.base_args, "-m", opencode_model),
                    input_mode=spec.input_mode,
                    capabilities=spec.capabilities,
                    json_output=spec.json_output,
                    extra_env=spec.extra_env,
                )
            self.register_transport(CliAgentTransport(resolved_spec))

        self.register_transport(ChatGPTWebTransport(self.config.browser, self.paths))

        int_registry = default_registry()
        for agent_id, name, env_kind in _BUILTIN_RELAY_AGENTS:
            detector = None
            try:
                adapter = int_registry.get(agent_id)
                detector = adapter.detect
            except AgentNotFoundError:
                pass
            self.register_transport(
                MailboxTransport(
                    agent_id,
                    self.store,
                    name=name,
                    environment=env_kind,
                    heartbeat_ttl_seconds=self.config.heartbeat_ttl_seconds,
                    poll_interval_seconds=self.config.poll_interval_seconds,
                    config_detector=detector,
                )
            )

        if "ollama" not in self.config.providers:
            explicit_ollama_model = os.environ.get("OLLAMA_MODEL", "").strip()
            self.register_transport(
                HttpAgentTransport(
                    "ollama",
                    name="Ollama Local HTTP",
                    base_url=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
                    model=explicit_ollama_model or "llama3.2",
                    api_style="ollama",
                    auto_select_model=not bool(explicit_ollama_model),
                )
            )

        if "openai" not in self.config.providers:
            self.register_transport(
                HttpAgentTransport(
                    "openai",
                    name="OpenAI REST API",
                    base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                    model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
                    api_key_env="OPENAI_API_KEY",
                    api_style="openai",
                )
            )

        for provider_id, pcfg in self.config.providers.items():
            if not pcfg.enabled:
                with self._lock:
                    self._transports.pop(provider_id, None)
                continue
            if pcfg.kind == "cli" and pcfg.command:
                base_spec = builtin_cli_map.get(provider_id)
                default_caps = CliAgentSpec(
                    agent_id=provider_id,
                    name=provider_id,
                    executable=pcfg.command,
                    base_args=(),
                ).capabilities
                self.register_transport(
                    CliAgentTransport(
                        CliAgentSpec(
                            agent_id=provider_id,
                            name=base_spec.name if base_spec else provider_id,
                            executable=pcfg.command,
                            base_args=(
                                tuple(pcfg.args)
                                if pcfg.args
                                else (base_spec.base_args if base_spec else ())
                            ),
                            input_mode=(
                                pcfg.input_mode
                                if pcfg.input_mode is not None
                                else (base_spec.input_mode if base_spec else "stdin")
                            ),
                            capabilities=base_spec.capabilities if base_spec else default_caps,
                            json_output=(
                                pcfg.json_output
                                if pcfg.json_output is not None
                                else (base_spec.json_output if base_spec else False)
                            ),
                        )
                    )
                )
            elif pcfg.kind == "http" and pcfg.base_url and pcfg.model:
                resolved_style = pcfg.api_style or (
                    "ollama" if provider_id == "ollama" else "openai"
                )
                self.register_transport(
                    HttpAgentTransport(
                        provider_id,
                        name=provider_id,
                        base_url=pcfg.base_url,
                        model=pcfg.model,
                        api_key_env=pcfg.api_key_env,
                        api_style=resolved_style,
                        extra_headers=pcfg.extra_headers,
                    )
                )

        if self.config.enable_mock_agent or os.environ.get("DUALAI_ENABLE_MOCK") == "1":
            self.register_transport(MockTransport("mock"))

    def register_transport(self, transport: AgentTransport) -> None:
        """Register or replace an agent transport backend."""
        safe_id = sanitize_identifier(transport.agent_id, field_name="agent_id")
        with self._lock:
            self._transports[safe_id] = transport

    def get_transport(self, agent_id: str) -> AgentTransport | None:
        """Return registered transport or synthesize a MailboxTransport for known sessions."""
        safe_id = sanitize_identifier(agent_id, field_name="agent_id")
        with self._lock:
            if safe_id in self._transports:
                return self._transports[safe_id]

        stored = self.store.get_agent(safe_id)
        if stored is not None and stored.kind == AgentKind.IDE_RELAY:
            mailbox = MailboxTransport(
                safe_id,
                self.store,
                name=stored.name,
                environment=stored.environment,
                protocols=stored.protocols,
                capabilities=stored.capabilities,
                heartbeat_ttl_seconds=self.config.heartbeat_ttl_seconds,
                poll_interval_seconds=self.config.poll_interval_seconds,
            )
            with self._lock:
                self._transports[safe_id] = mailbox
            return mailbox
        return None

    def register_session(
        self,
        agent_id: str,
        *,
        name: str | None = None,
        environment: str = "ide",
        capabilities: list[Capability] | None = None,
        protocols: list[str] | None = None,
        notes: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgentRecord:
        """Register or refresh an active peer/IDE agent session for relay communication."""
        safe_id = sanitize_identifier(agent_id, field_name="agent_id")
        now = utc_now()
        existing = self.store.get_agent(safe_id)
        record = AgentRecord(
            agent_id=safe_id,
            name=name or (existing.name if existing else safe_id),
            kind=AgentKind.IDE_RELAY,
            environment=environment,
            status=AgentAvailability.ACTIVELY_RESPONSIVE,
            protocols=protocols or (existing.protocols if existing else ["mcp", "mailbox"]),
            capabilities=capabilities
            or (
                existing.capabilities
                if existing
                else [
                    Capability.CHAT,
                    Capability.CODE_REVIEW,
                    Capability.ARCHITECTURE_REVIEW,
                    Capability.MAILBOX,
                    Capability.MULTI_TURN,
                ]
            ),
            supports_conversations=True,
            config_detected=True,
            last_seen_at=now,
            last_verified_at=now,
            notes=notes or "Active relay session registered.",
            metadata=metadata or (existing.metadata if existing else {}),
        )
        self.store.upsert_agent(record)
        self.get_transport(safe_id)
        return record

    def heartbeat(self, agent_id: str) -> AgentRecord:
        """Update the last-seen timestamp for an active relay agent session."""
        safe_id = sanitize_identifier(agent_id, field_name="agent_id")
        existing = self.store.get_agent(safe_id)
        if existing is None:
            return self.register_session(safe_id)
        now = utc_now()
        updated = existing.model_copy(
            update={
                "status": AgentAvailability.ACTIVELY_RESPONSIVE,
                "last_seen_at": now,
                "last_verified_at": now,
            }
        )
        return self.store.upsert_agent(updated)

    def list_agents(self, *, only_available: bool = False) -> list[AgentRecord]:
        """Discover and probe all known transport and dynamic relay agents."""
        records: dict[str, AgentRecord] = {}
        with self._lock:
            transports = list(self._transports.values())

        for transport in transports:
            rec = transport.probe()
            records[rec.agent_id] = rec

        for stored in self.store.list_agents():
            if stored.agent_id not in records:
                resolved_transport = self.get_transport(stored.agent_id)
                if resolved_transport is not None:
                    records[stored.agent_id] = resolved_transport.probe()
                else:
                    records[stored.agent_id] = stored

        result = sorted(records.values(), key=lambda item: item.agent_id)
        if only_available:
            active_states = {
                AgentAvailability.AVAILABLE,
                AgentAvailability.CONNECTED,
                AgentAvailability.ACTIVELY_RESPONSIVE,
            }
            result = [item for item in result if item.status in active_states]
        return result

    def get_agent_status(self, agent_id: str) -> AgentRecord:
        """Return live availability record for `agent_id` or raise AgentNotFoundError."""
        transport = self.get_transport(agent_id)
        if transport is None:
            raise AgentNotFoundError(agent_id)
        return transport.probe()

    def submit(
        self,
        prompt: str,
        *,
        target: str,
        source: str | None = None,
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        conversation_id: str | None = None,
        timeout_seconds: int | None = None,
        idempotency_key: str | None = None,
        wait: bool = True,
        wait_for_offline: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[RequestEnvelope, ResponseEnvelope | None]:
        """Submit a request to `target`, optionally waiting for completion."""
        transport = self.get_transport(target)
        if transport is None:
            raise AgentNotFoundError(target)

        parsed_mode = RequestMode(mode) if isinstance(mode, str) else mode
        resolved_timeout = timeout_seconds or (
            self.config.deep_timeout_seconds
            if parsed_mode == RequestMode.DEEP
            else self.config.default_timeout_seconds
        )

        validated_attachments: list[AttachmentRef] = []
        for raw_att in attachments or []:
            validated_attachments.append(
                validate_attachment_path(raw_att, max_bytes=self.config.max_attachment_bytes)
            )

        if isinstance(transport, MailboxTransport) and wait and not wait_for_offline:
            probe_rec = transport.probe()
            if probe_rec.status not in {
                AgentAvailability.CONNECTED,
                AgentAvailability.ACTIVELY_RESPONSIVE,
            }:
                raise AgentUnavailableError(
                    transport.agent_id,
                    probe_rec.notes or "Relay agent does not have an active connected session.",
                )

        def _create_and_persist() -> tuple[RequestEnvelope, ResponseEnvelope | None, bool]:
            if idempotency_key:
                existing = self.store.find_by_idempotency_key(idempotency_key)
                if existing is not None:
                    return existing, self.store.get_response(existing.request_id), False

            req_meta = dict(metadata or {})
            if conversation_id:
                conv_id = sanitize_identifier(conversation_id, field_name="conversation_id")
                conv_ref = self.store.get_conversation(conv_id)
                if conv_ref is None:
                    conv_ref = ConversationRef(conversation_id=conv_id, agent_id=transport.agent_id)
                    self.store.save_conversation(conv_ref)
                if conv_ref.external_ref and "external_ref" not in req_meta:
                    req_meta["external_ref"] = conv_ref.external_ref
            else:
                conv_ref = ConversationRef(
                    conversation_id=new_conversation_id(),
                    agent_id=transport.agent_id,
                )
                self.store.save_conversation(conv_ref)
                conv_id = conv_ref.conversation_id

            new_req = RequestEnvelope(
                source_agent=source or self.config.default_source_agent,
                target_agent=transport.agent_id,
                prompt=prompt,
                mode=parsed_mode,
                context=context or [],
                attachments=validated_attachments,
                conversation_id=conv_id,
                timeout_seconds=resolved_timeout,
                status=RequestStatus.QUEUED,
                idempotency_key=idempotency_key,
                metadata=req_meta,
            )
            self.store.save_request(new_req)
            return new_req, None, True

        if idempotency_key:
            with self.store.idempotency_lock(idempotency_key):
                request, existing_resp, created = _create_and_persist()
        else:
            request, existing_resp, created = _create_and_persist()

        if not created:
            return request, existing_resp

        if not wait:
            if not isinstance(transport, MailboxTransport):
                thread = threading.Thread(
                    target=self._run_direct_request,
                    args=(request, transport),
                    name=f"dualai-{request.request_id}",
                    daemon=True,
                )
                with self._lock:
                    self._bg_threads = [t for t in self._bg_threads if t.is_alive()]
                    self._bg_threads.append(thread)
                thread.start()
            return request, None

        if isinstance(transport, MailboxTransport):
            response = transport.execute(request)
            self._finalize_response(request, response)
            return self.store.get_request(request.request_id), response

        response = self._run_direct_request(request, transport)
        return self.store.get_request(request.request_id), response

    def _run_direct_request(
        self,
        request: RequestEnvelope,
        transport: AgentTransport,
    ) -> ResponseEnvelope:
        try:
            running_req = self.store.transition_request_status(
                request.request_id, RequestStatus.RUNNING
            )
        except InvalidStateTransitionError:
            current = self.store.get_request(request.request_id)
            existing_resp = self.store.get_response(request.request_id)
            if existing_resp is not None:
                return existing_resp
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=transport.agent_id,
                status=current.status,
                content="",
                conversation_id=request.conversation_id,
            )

        start = time.monotonic()
        try:
            response = transport.execute(running_req)
        except Exception as exc:
            response = ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=transport.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="unhandled_transport_exception",
                    message=redact_secrets(str(exc)),
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        self._finalize_response(running_req, response)
        return response

    def _finalize_response(self, request: RequestEnvelope, response: ResponseEnvelope) -> bool:
        try:
            self.store.transition_request_status(request.request_id, response.status)
        except (InvalidStateTransitionError, RequestNotFoundError):
            return False

        self.store.save_response(response)
        if request.conversation_id:
            self.store.increment_conversation_turn(
                request.conversation_id,
                external_ref=response.external_ref,
            )
        return True

    def poll_inbox(self, agent_id: str, *, claim: bool = False) -> list[RequestEnvelope]:
        """Fetch pending queued requests addressed to a relay agent (optionally claiming one)."""
        safe_id = sanitize_identifier(agent_id, field_name="agent_id")
        if claim:
            claimed = self.store.claim_next_queued_request(safe_id)
            return [claimed] if claimed is not None else []
        return self.store.list_requests(status=RequestStatus.QUEUED, target_agent=safe_id)

    def claim_request(self, request_id: str, agent_id: str) -> RequestEnvelope:
        """Atomically claim a queued request for `agent_id`."""
        safe_agent = sanitize_identifier(agent_id, field_name="agent_id")
        req = self.store.get_request(request_id)
        if req.target_agent != safe_agent:
            raise AgentNotFoundError(
                f"{safe_agent} (request '{request_id}' targets '{req.target_agent}')"
            )
        return self.store.transition_request_status(
            request_id,
            RequestStatus.RUNNING,
            expected_current=RequestStatus.QUEUED,
            metadata_updates={"claimed_by": safe_agent},
        )

    def submit_response(
        self,
        request_id: str,
        *,
        responder_agent: str,
        content: str,
        status: RequestStatus = RequestStatus.COMPLETED,
        external_ref: str | None = None,
        error_message: str | None = None,
    ) -> ResponseEnvelope:
        """Complete a queued or running relay request with a peer agent's response."""
        req = self.store.get_request(request_id)
        safe_responder = sanitize_identifier(responder_agent, field_name="responder_agent")
        if req.target_agent != safe_responder:
            raise SecurityViolationError(
                f"Responder '{safe_responder}' is not authorized to complete request "
                f"'{request_id}' addressed to '{req.target_agent}'."
            )
        if status not in TERMINAL_STATUSES:
            raise ProtocolValidationError(
                f"submit_response requires a terminal status, got '{status.value}'."
            )
        error = (
            ErrorDetail(
                code="agent_reported_failure",
                message=error_message or "Relay agent reported failure.",
            )
            if status == RequestStatus.FAILED
            else None
        )
        response = ResponseEnvelope(
            request_id=req.request_id,
            responder_agent=safe_responder,
            status=status,
            content=content,
            conversation_id=req.conversation_id,
            external_ref=external_ref,
            error=error,
        )
        if not self._finalize_response(req, response):
            latest = self.store.get_request(request_id)
            raise InvalidStateTransitionError(
                request_id, latest.status.value, status.value
            )
        self.heartbeat(safe_responder)
        return response

    def get_request(self, request_id: str) -> RequestEnvelope:
        """Retrieve stored request metadata and status."""
        return self.store.get_request(request_id)

    def get_response(self, request_id: str) -> ResponseEnvelope | None:
        """Retrieve stored response payload for `request_id`, if available."""
        return self.store.get_response(request_id)

    def list_requests(
        self,
        *,
        status: RequestStatus | None = None,
        target_agent: str | None = None,
        limit: int = 50,
    ) -> list[RequestEnvelope]:
        """List recent requests filtered optionally by status or target."""
        return self.store.list_requests(status=status, target_agent=target_agent, limit=limit)

    def cancel_request(self, request_id: str) -> RequestEnvelope:
        """Cancel an active queued or running request."""
        req = self.store.get_request(request_id)
        if req.status in TERMINAL_STATUSES:
            return req
        transport = self.get_transport(req.target_agent)
        if transport is not None:
            transport.cancel(request_id)
        try:
            updated = self.store.transition_request_status(request_id, RequestStatus.CANCELLED)
        except InvalidStateTransitionError:
            return self.store.get_request(request_id)
        self.store.save_response(
            ResponseEnvelope(
                request_id=request_id,
                responder_agent=req.target_agent,
                status=RequestStatus.CANCELLED,
                content="",
                conversation_id=req.conversation_id,
                error=ErrorDetail(code="cancelled", message="Request cancelled by caller."),
            )
        )
        return updated

    def compare(
        self,
        prompt: str,
        *,
        targets: list[str],
        source: str | None = None,
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        timeout_seconds: int | None = None,
    ) -> ComparisonResult:
        """Send one task concurrently to multiple agents and aggregate their responses."""
        if not targets:
            raise ValueError("At least one target agent must be provided.")
        start = time.monotonic()
        unique_targets = list(dict.fromkeys(targets))
        request_ids: dict[str, str] = {}
        responses: dict[str, ResponseEnvelope] = {}
        succeeded: list[str] = []
        failed: list[str] = []

        def _dispatch_one(agent: str) -> tuple[str, str, ResponseEnvelope]:
            try:
                req, resp = self.submit(
                    prompt,
                    target=agent,
                    source=source,
                    mode=mode,
                    context=context,
                    attachments=attachments,
                    timeout_seconds=timeout_seconds,
                    wait=True,
                )
                assert resp is not None
                return agent, req.request_id, resp
            except Exception as exc:
                return (
                    agent,
                    "",
                    ResponseEnvelope(
                        request_id=f"failed_{agent}",
                        responder_agent=agent,
                        status=RequestStatus.FAILED,
                        content="",
                        error=ErrorDetail(
                            code="dispatch_error",
                            message=redact_secrets(str(exc)),
                        ),
                    ),
                )

        max_workers = min(8, len(unique_targets))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_dispatch_one, agent) for agent in unique_targets]
            for future in as_completed(futures):
                agent, req_id, resp = future.result()
                if req_id:
                    request_ids[agent] = req_id
                responses[agent] = resp
                if resp.status == RequestStatus.COMPLETED:
                    succeeded.append(agent)
                else:
                    failed.append(agent)

        return ComparisonResult(
            prompt=prompt,
            targets=unique_targets,
            request_ids=request_ids,
            responses=responses,
            succeeded=sorted(succeeded),
            failed=sorted(failed),
            elapsed_ms=int((time.monotonic() - start) * 1000),
        )

    def wait_background_tasks(self, timeout: float = 5.0) -> None:
        """Join any in-flight async background direct threads cleanly."""
        with self._lock:
            threads = list(self._bg_threads)
            self._bg_threads.clear()
        deadline = time.monotonic() + timeout
        for thread in threads:
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(timeout=remaining)
