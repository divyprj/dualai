"""Domain exception hierarchy for DualAI."""

from __future__ import annotations


class DualAIError(Exception):
    """Base exception for all DualAI errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "dualai_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class ProtocolValidationError(DualAIError):
    """Raised when a protocol envelope or identifier fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="protocol_validation_error", retryable=False)


class SecurityViolationError(DualAIError):
    """Raised when a path, identifier, or payload violates security constraints."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="security_violation", retryable=False)


class AgentNotFoundError(DualAIError):
    """Raised when a target or source agent ID does not exist."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(
            f"Agent '{agent_id}' is not registered or configured.",
            code="agent_not_found",
            retryable=False,
        )
        self.agent_id = agent_id


class AgentUnavailableError(DualAIError):
    """Raised when an agent exists but cannot currently accept work."""

    def __init__(self, agent_id: str, reason: str = "") -> None:
        detail = f": {reason}" if reason else ""
        super().__init__(
            f"Agent '{agent_id}' is unavailable{detail}",
            code="agent_unavailable",
            retryable=True,
        )
        self.agent_id = agent_id


class RequestNotFoundError(DualAIError):
    """Raised when a request ID cannot be found in the state store."""

    def __init__(self, request_id: str) -> None:
        super().__init__(
            f"Request '{request_id}' was not found.",
            code="request_not_found",
            retryable=False,
        )
        self.request_id = request_id


class InvalidStateTransitionError(DualAIError):
    """Raised when attempting an illegal request lifecycle state transition."""

    def __init__(self, request_id: str, current: str, target: str) -> None:
        super().__init__(
            f"Cannot transition request '{request_id}' from '{current}' to '{target}'.",
            code="invalid_state_transition",
            retryable=False,
        )


class RequestTimeoutError(DualAIError):
    """Raised when waiting for an agent response exceeds its timeout."""

    def __init__(self, request_id: str, timeout_seconds: int) -> None:
        super().__init__(
            f"Request '{request_id}' timed out after {timeout_seconds}s.",
            code="request_timeout",
            retryable=True,
        )
        self.request_id = request_id
        self.timeout_seconds = timeout_seconds


class TransportError(DualAIError):
    """Raised when an underlying transport or provider backend fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "transport_error",
        retryable: bool = True,
    ) -> None:
        super().__init__(message, code=code, retryable=retryable)


class StorageError(DualAIError):
    """Raised when atomic state persistence fails or times out on a lock."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message, code="storage_error", retryable=retryable)
