"""Relay mailbox transport for IDE and desktop agents communicating via DualAI queues."""

from __future__ import annotations

import time
from collections.abc import Callable

from dualai.protocol.models import (
    TERMINAL_STATUSES,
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
from dualai.storage.store import StateStore
from dualai.transports.base import AgentTransport


class MailboxTransport(AgentTransport):
    """Connects interactive IDE/desktop agents (e.g. Cursor, Antigravity) via atomic queues."""

    def __init__(
        self,
        agent_id: str,
        store: StateStore,
        *,
        name: str,
        environment: str = "ide",
        protocols: list[str] | None = None,
        capabilities: list[Capability] | None = None,
        heartbeat_ttl_seconds: float = 90.0,
        poll_interval_seconds: float = 0.25,
        config_detector: Callable[[], bool] | None = None,
    ) -> None:
        self.agent_id = agent_id
        self._store = store
        self._name = name
        self._environment = environment
        self._protocols = protocols or ["mcp", "mailbox"]
        self._capabilities = capabilities or [
            Capability.CHAT,
            Capability.CODE_REVIEW,
            Capability.ARCHITECTURE_REVIEW,
            Capability.MAILBOX,
            Capability.MULTI_TURN,
        ]
        self._heartbeat_ttl = heartbeat_ttl_seconds
        self._poll_interval = poll_interval_seconds
        self._config_detector = config_detector

    def probe(self) -> AgentRecord:
        stored = self._store.get_agent(self.agent_id)
        detected = self._config_detector() if self._config_detector else False
        now = utc_now()

        if stored is not None and stored.last_seen_at is not None:
            age = (now - stored.last_seen_at).total_seconds()
            if age <= self._heartbeat_ttl:
                live_status = stored.status
                if live_status not in {
                    AgentAvailability.CONNECTED,
                    AgentAvailability.ACTIVELY_RESPONSIVE,
                }:
                    live_status = AgentAvailability.CONNECTED
                return stored.model_copy(
                    update={
                        "status": live_status,
                        "config_detected": detected or stored.config_detected,
                        "last_verified_at": now,
                    }
                )
            notes = (
                f"Last heartbeat {int(age)}s ago (stale > {int(self._heartbeat_ttl)}s); "
                "agent session not actively polling."
            )
            return stored.model_copy(
                update={
                    "status": (
                        AgentAvailability.REGISTERED if detected else AgentAvailability.UNAVAILABLE
                    ),
                    "config_detected": detected or stored.config_detected,
                    "last_verified_at": now,
                    "notes": notes,
                }
            )

        status = AgentAvailability.REGISTERED if detected else AgentAvailability.UNAVAILABLE
        note = (
            "Integration configuration detected; waiting for active MCP/session registration."
            if detected
            else "No active session or configuration detected."
        )
        return AgentRecord(
            agent_id=self.agent_id,
            name=self._name,
            kind=AgentKind.IDE_RELAY,
            environment=self._environment,
            status=status,
            protocols=self._protocols,
            capabilities=self._capabilities,
            supports_conversations=True,
            config_detected=detected,
            last_verified_at=now,
            notes=note,
        )

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        """Wait for a connected relay agent to claim and respond to `request`."""
        start = time.monotonic()
        deadline = start + request.timeout_seconds

        while time.monotonic() < deadline:
            existing_response = self._store.get_response(request.request_id)
            if existing_response is not None:
                return existing_response

            current_req = self._store.get_request(request.request_id)
            if current_req.status in TERMINAL_STATUSES:
                return ResponseEnvelope(
                    request_id=request.request_id,
                    responder_agent=self.agent_id,
                    status=current_req.status,
                    content="",
                    conversation_id=request.conversation_id,
                    error=ErrorDetail(
                        code=f"request_{current_req.status.value}",
                        message=f"Request ended with status '{current_req.status.value}'.",
                        retryable=current_req.status == RequestStatus.TIMED_OUT,
                    ),
                    latency_ms=int((time.monotonic() - start) * 1000),
                )

            time.sleep(min(self._poll_interval, max(0.01, deadline - time.monotonic())))

        return ResponseEnvelope(
            request_id=request.request_id,
            responder_agent=self.agent_id,
            status=RequestStatus.TIMED_OUT,
            content="",
            conversation_id=request.conversation_id,
            error=ErrorDetail(
                code="request_timeout",
                message=(
                    f"Relay agent '{self.agent_id}' did not respond within "
                    f"{request.timeout_seconds}s."
                ),
                retryable=True,
            ),
            latency_ms=int((time.monotonic() - start) * 1000),
        )
