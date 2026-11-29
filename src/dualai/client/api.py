"""Public Python client interfaces for DualAI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import anyio

from dualai.config.paths import DualAIPaths
from dualai.config.settings import DualAIConfig
from dualai.core.engine import DualAIEngine
from dualai.protocol.models import (
    AgentRecord,
    Capability,
    ComparisonResult,
    ContextItem,
    RequestEnvelope,
    RequestMode,
    RequestStatus,
    ResponseEnvelope,
)


class DualAIClient:
    """High-level synchronous Python API for cross-agent communication."""

    def __init__(
        self,
        *,
        config: DualAIConfig | None = None,
        paths: DualAIPaths | None = None,
        base_dir: Path | str | None = None,
        register_defaults: bool = True,
    ) -> None:
        self.engine = DualAIEngine(
            config=config,
            paths=paths,
            base_dir=base_dir,
            register_defaults=register_defaults,
        )

    def __enter__(self) -> DualAIClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self, timeout: float = 5.0) -> None:
        """Wait briefly for any background async requests to finalize."""
        self.engine.wait_background_tasks(timeout=timeout)

    def list_agents(self, *, only_available: bool = False) -> list[AgentRecord]:
        """Discover registered and live agents."""
        return self.engine.list_agents(only_available=only_available)

    def agent_status(self, agent_id: str) -> AgentRecord:
        """Inspect availability and capabilities for a specific agent."""
        return self.engine.get_agent_status(agent_id)

    def query(
        self,
        prompt: str,
        *,
        target: str | None = None,
        source: str = "python-client",
        deep_mode: bool = False,
        mode: RequestMode | str | None = None,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        conversation_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[bool, str]:
        """Submit a prompt and return `(success, text_or_error_message)`."""
        resolved_target = target or self.engine.config.default_target_agent or "chatgpt"
        resolved_mode: RequestMode | str = (
            mode if mode is not None else (RequestMode.DEEP if deep_mode else RequestMode.STANDARD)
        )
        _, response = self.engine.submit(
            prompt,
            target=resolved_target,
            source=source,
            mode=resolved_mode,
            context=context,
            attachments=attachments,
            conversation_id=conversation_id,
            timeout_seconds=timeout,
            idempotency_key=idempotency_key,
            wait=True,
        )
        if response is None:
            return False, "No response returned."
        if response.status == RequestStatus.COMPLETED:
            return True, response.content
        err_msg = response.error.message if response.error else f"Status: {response.status.value}"
        return False, err_msg

    def send(
        self,
        prompt: str,
        *,
        target: str,
        source: str = "python-client",
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        conversation_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
        wait: bool = True,
        wait_for_offline: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[RequestEnvelope, ResponseEnvelope | None]:
        """Submit a full structured request envelope and optionally wait for response."""
        return self.engine.submit(
            prompt,
            target=target,
            source=source,
            mode=mode,
            context=context,
            attachments=attachments,
            conversation_id=conversation_id,
            timeout_seconds=timeout,
            idempotency_key=idempotency_key,
            wait=wait,
            wait_for_offline=wait_for_offline,
            metadata=metadata,
        )

    def get_request(self, request_id: str) -> RequestEnvelope:
        """Fetch request state by ID."""
        return self.engine.get_request(request_id)

    def get_response(self, request_id: str) -> ResponseEnvelope | None:
        """Fetch response payload by request ID."""
        return self.engine.get_response(request_id)

    def list_requests(
        self,
        *,
        status: RequestStatus | None = None,
        target_agent: str | None = None,
        limit: int = 50,
    ) -> list[RequestEnvelope]:
        """List recent requests."""
        return self.engine.list_requests(status=status, target_agent=target_agent, limit=limit)

    def cancel(self, request_id: str) -> RequestEnvelope:
        """Cancel an active request."""
        return self.engine.cancel_request(request_id)

    def compare(
        self,
        prompt: str,
        *,
        targets: list[str],
        source: str = "python-client",
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        timeout: int | None = None,
    ) -> ComparisonResult:
        """Send one prompt concurrently across multiple agents and compare outputs."""
        return self.engine.compare(
            prompt,
            targets=targets,
            source=source,
            mode=mode,
            context=context,
            attachments=attachments,
            timeout_seconds=timeout,
        )

    def register_session(
        self,
        agent_id: str,
        *,
        name: str | None = None,
        environment: str = "ide",
        capabilities: list[Capability] | None = None,
    ) -> AgentRecord:
        """Register an active relay session for peer communication."""
        return self.engine.register_session(
            agent_id,
            name=name,
            environment=environment,
            capabilities=capabilities,
        )

    def heartbeat(self, agent_id: str) -> AgentRecord:
        """Refresh relay session liveness."""
        return self.engine.heartbeat(agent_id)

    def poll_inbox(self, agent_id: str, *, claim: bool = False) -> list[RequestEnvelope]:
        """Fetch pending queued requests addressed to `agent_id`."""
        return self.engine.poll_inbox(agent_id, claim=claim)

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
        """Submit a response for a relay request."""
        return self.engine.submit_response(
            request_id,
            responder_agent=responder_agent,
            content=content,
            status=status,
            external_ref=external_ref,
            error_message=error_message,
        )


class AsyncDualAIClient:
    """Async-friendly wrapper offloading blocking I/O to worker threads via AnyIO."""

    def __init__(
        self,
        *,
        config: DualAIConfig | None = None,
        paths: DualAIPaths | None = None,
        base_dir: Path | str | None = None,
        register_defaults: bool = True,
    ) -> None:
        self._sync = DualAIClient(
            config=config,
            paths=paths,
            base_dir=base_dir,
            register_defaults=register_defaults,
        )

    @property
    def engine(self) -> DualAIEngine:
        """Expose underlying engine instance."""
        return self._sync.engine

    async def list_agents(self, *, only_available: bool = False) -> list[AgentRecord]:
        return await anyio.to_thread.run_sync(
            lambda: self._sync.list_agents(only_available=only_available)
        )

    async def query(
        self,
        prompt: str,
        *,
        target: str | None = None,
        source: str = "python-async-client",
        deep_mode: bool = False,
        mode: RequestMode | str | None = None,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        conversation_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[bool, str]:
        return await anyio.to_thread.run_sync(
            lambda: self._sync.query(
                prompt,
                target=target,
                source=source,
                deep_mode=deep_mode,
                mode=mode,
                context=context,
                attachments=attachments,
                conversation_id=conversation_id,
                timeout=timeout,
                idempotency_key=idempotency_key,
            )
        )

    async def send(
        self,
        prompt: str,
        *,
        target: str,
        source: str = "python-async-client",
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        attachments: list[str | Path] | None = None,
        conversation_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
        wait: bool = True,
    ) -> tuple[RequestEnvelope, ResponseEnvelope | None]:
        return await anyio.to_thread.run_sync(
            lambda: self._sync.send(
                prompt,
                target=target,
                source=source,
                mode=mode,
                context=context,
                attachments=attachments,
                conversation_id=conversation_id,
                timeout=timeout,
                idempotency_key=idempotency_key,
                wait=wait,
            )
        )

    async def compare(
        self,
        prompt: str,
        *,
        targets: list[str],
        source: str = "python-async-client",
        mode: RequestMode | str = RequestMode.STANDARD,
        context: list[ContextItem] | None = None,
        timeout: int | None = None,
    ) -> ComparisonResult:
        return await anyio.to_thread.run_sync(
            lambda: self._sync.compare(
                prompt,
                targets=targets,
                source=source,
                mode=mode,
                context=context,
                timeout=timeout,
            )
        )
