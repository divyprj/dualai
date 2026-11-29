"""Deterministic mock transport for unit, protocol, MCP, and multi-agent testing."""

from __future__ import annotations

import time
from collections.abc import Callable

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
from dualai.transports.base import AgentTransport

MockHandler = Callable[[RequestEnvelope], str]


class MockTransport(AgentTransport):
    """In-process deterministic agent backend for testing without external deps."""

    def __init__(
        self,
        agent_id: str = "mock",
        *,
        name: str = "Mock Echo Agent",
        handler: MockHandler | None = None,
        delay_seconds: float = 0.0,
        fail_with: str | None = None,
        available: bool = True,
    ) -> None:
        self.agent_id = agent_id
        self.name = name
        self._handler = handler
        self._delay_seconds = delay_seconds
        self._fail_with = fail_with
        self._available = available
        self.received_requests: list[RequestEnvelope] = []

    def probe(self) -> AgentRecord:
        status = (
            AgentAvailability.ACTIVELY_RESPONSIVE
            if self._available
            else AgentAvailability.UNAVAILABLE
        )
        return AgentRecord(
            agent_id=self.agent_id,
            name=self.name,
            kind=AgentKind.MOCK,
            environment="in-process",
            status=status,
            protocols=["internal-mock"],
            capabilities=[
                Capability.CHAT,
                Capability.CODE_REVIEW,
                Capability.ARCHITECTURE_REVIEW,
                Capability.RESEARCH,
                Capability.DEBUGGING,
                Capability.DEEP_THINKING,
                Capability.MULTI_TURN,
            ],
            supports_conversations=True,
            config_detected=True,
            last_verified_at=utc_now(),
            notes="Deterministic mock backend for testing.",
        )

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        start = time.monotonic()
        self.received_requests.append(request)

        if self._delay_seconds > 0:
            if self._delay_seconds > request.timeout_seconds:
                time.sleep(min(self._delay_seconds, 0.05))
                return ResponseEnvelope(
                    request_id=request.request_id,
                    responder_agent=self.agent_id,
                    status=RequestStatus.TIMED_OUT,
                    content="",
                    conversation_id=request.conversation_id,
                    error=ErrorDetail(
                        code="request_timeout",
                        message=f"Mock transport exceeded timeout of {request.timeout_seconds}s.",
                        retryable=True,
                    ),
                    latency_ms=int((time.monotonic() - start) * 1000),
                )
            time.sleep(self._delay_seconds)

        if self._fail_with is not None:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="mock_failure",
                    message=self._fail_with,
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        body = (
            self._handler(request)
            if self._handler is not None
            else f"[{self.agent_id}] Echo ({request.mode.value}): {request.prompt}"
        )
        return ResponseEnvelope(
            request_id=request.request_id,
            responder_agent=self.agent_id,
            status=RequestStatus.COMPLETED,
            content=body,
            format="markdown",
            conversation_id=request.conversation_id,
            external_ref=f"mock://{self.agent_id}/{request.conversation_id or request.request_id}",
            latency_ms=int((time.monotonic() - start) * 1000),
        )
