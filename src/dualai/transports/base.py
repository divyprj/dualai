"""Transport interface contract for DualAI agent backends."""

from __future__ import annotations

from abc import ABC, abstractmethod

from dualai.protocol.models import AgentRecord, RequestEnvelope, ResponseEnvelope


class AgentTransport(ABC):
    """Abstract interface implemented by all DualAI destination transports."""

    agent_id: str

    @abstractmethod
    def probe(self) -> AgentRecord:
        """Inspect and return current availability and capabilities of this agent."""

    @abstractmethod
    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        """Execute a request synchronously and return a structured ResponseEnvelope."""

    def cancel(self, request_id: str) -> bool:
        """Attempt best-effort cancellation of an in-flight request."""
        return False
