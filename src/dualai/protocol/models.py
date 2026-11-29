"""Universal DualAI communication protocol schemas and lifecycle rules."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from dualai.protocol.errors import ProtocolValidationError

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def is_valid_identifier(value: str) -> bool:
    """Return True if `value` is a safe single-segment identifier without traversal."""
    cleaned = value.strip()
    return bool(IDENTIFIER_PATTERN.match(cleaned)) and ".." not in cleaned


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def new_request_id() -> str:
    """Generate a collision-free, filesystem-safe request ID."""
    return f"req_{uuid.uuid4().hex[:16]}"


def new_conversation_id() -> str:
    """Generate a collision-free, filesystem-safe conversation ID."""
    return f"conv_{uuid.uuid4().hex[:12]}"


class RequestStatus(str, Enum):
    """Explicit lifecycle states for a cross-agent request."""

    QUEUED = "queued"
    DISPATCHED = "dispatched"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


TERMINAL_STATUSES: frozenset[RequestStatus] = frozenset(
    {
        RequestStatus.COMPLETED,
        RequestStatus.FAILED,
        RequestStatus.TIMED_OUT,
        RequestStatus.CANCELLED,
    }
)

_ALLOWED_TRANSITIONS: dict[RequestStatus, frozenset[RequestStatus]] = {
    RequestStatus.QUEUED: frozenset(
        {
            RequestStatus.DISPATCHED,
            RequestStatus.RUNNING,
            RequestStatus.COMPLETED,
            RequestStatus.FAILED,
            RequestStatus.TIMED_OUT,
            RequestStatus.CANCELLED,
        }
    ),
    RequestStatus.DISPATCHED: frozenset(
        {
            RequestStatus.RUNNING,
            RequestStatus.COMPLETED,
            RequestStatus.FAILED,
            RequestStatus.TIMED_OUT,
            RequestStatus.CANCELLED,
        }
    ),
    RequestStatus.RUNNING: frozenset(
        {
            RequestStatus.COMPLETED,
            RequestStatus.FAILED,
            RequestStatus.TIMED_OUT,
            RequestStatus.CANCELLED,
        }
    ),
    RequestStatus.COMPLETED: frozenset(),
    RequestStatus.FAILED: frozenset(),
    RequestStatus.TIMED_OUT: frozenset(),
    RequestStatus.CANCELLED: frozenset(),
}


def can_transition(current: RequestStatus, target: RequestStatus) -> bool:
    """Return whether transitioning from `current` to `target` is valid."""
    return target in _ALLOWED_TRANSITIONS[current]


class AgentAvailability(str, Enum):
    """Distinguishes static registration from live connectivity and responsiveness."""

    REGISTERED = "registered"
    AVAILABLE = "available"
    CONNECTED = "connected"
    ACTIVELY_RESPONSIVE = "actively_responsive"
    UNAVAILABLE = "unavailable"


class AgentKind(str, Enum):
    """High-level transport category for a DualAI agent."""

    CLI = "cli"
    HTTP = "http"
    BROWSER = "browser"
    IDE_RELAY = "ide_relay"
    MOCK = "mock"


class RequestMode(str, Enum):
    """Normalized task intent modes across heterogeneous AI agents."""

    STANDARD = "standard"
    DEEP = "deep"
    REVIEW = "review"
    ARCHITECTURE = "architecture"
    RESEARCH = "research"
    DEBUG = "debug"


class Capability(str, Enum):
    """Standardized agent capability declarations."""

    CHAT = "chat"
    CODE_REVIEW = "code_review"
    ARCHITECTURE_REVIEW = "architecture_review"
    RESEARCH = "research"
    DEBUGGING = "debugging"
    DEEP_THINKING = "deep_thinking"
    IMAGE_GENERATION = "image_generation"
    VISION = "vision"
    MAILBOX = "mailbox"
    MULTI_TURN = "multi_turn"


class ContextItem(BaseModel):
    """Structured context payload passed alongside a prompt."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["snippet", "file_ref", "diff", "structured_json", "note"] = "snippet"
    title: str | None = None
    content: str = ""
    language: str | None = None
    path: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AttachmentRef(BaseModel):
    """Validated file reference attached to a request."""

    model_config = ConfigDict(extra="forbid")

    path: str
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None


class ArtifactRef(BaseModel):
    """Reference to a file artifact produced by an agent response."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    path: str
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ErrorDetail(BaseModel):
    """Structured failure payload attached to failed or timed-out responses."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ConversationRef(BaseModel):
    """Persistent conversation mapping across turns and external thread/session IDs."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(default_factory=new_conversation_id)
    agent_id: str
    external_ref: str | None = None
    title: str | None = None
    turn_count: int = 0
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RequestEnvelope(BaseModel):
    """Standardized request envelope transmitted through the DualAI core."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "2.0"
    request_id: str = Field(default_factory=new_request_id)
    source_agent: str = "cli"
    target_agent: str
    prompt: str
    mode: RequestMode = RequestMode.STANDARD
    context: list[ContextItem] = Field(default_factory=list)
    attachments: list[AttachmentRef] = Field(default_factory=list)
    conversation_id: str | None = None
    timeout_seconds: int = Field(default=120, ge=1, le=3600)
    status: RequestStatus = RequestStatus.QUEUED
    idempotency_key: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("prompt")
    @classmethod
    def validate_prompt_non_empty(cls, value: str) -> str:
        """Ensure prompts contain non-whitespace content."""
        if not value or not value.strip():
            raise ProtocolValidationError("Prompt must not be empty.")
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        """Ensure request_id is safe for filesystem persistence."""
        cleaned = value.strip()
        if not is_valid_identifier(cleaned):
            raise ProtocolValidationError(f"Invalid request_id: {value!r}")
        return cleaned

    @field_validator("conversation_id")
    @classmethod
    def validate_conversation_id(cls, value: str | None) -> str | None:
        """Ensure optional conversation_id is safe for filesystem persistence."""
        if value is None:
            return None
        cleaned = value.strip()
        if not is_valid_identifier(cleaned):
            raise ProtocolValidationError(f"Invalid conversation_id: {value!r}")
        return cleaned

    @field_validator("source_agent", "target_agent")
    @classmethod
    def validate_agent_slug(cls, value: str) -> str:
        """Ensure agent IDs are non-empty safe identifiers."""
        cleaned = value.strip()
        if not is_valid_identifier(cleaned):
            raise ProtocolValidationError(f"Invalid agent identifier: {value!r}")
        return cleaned


class ResponseEnvelope(BaseModel):
    """Standardized response envelope returned by a target agent."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "2.0"
    request_id: str
    responder_agent: str
    status: RequestStatus
    content: str = ""
    format: Literal["markdown", "json", "text"] = "markdown"
    conversation_id: str | None = None
    external_ref: str | None = None
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    error: ErrorDetail | None = None
    latency_ms: int | None = None
    untrusted: bool = True
    created_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentRecord(BaseModel):
    """Discovery and runtime state description for an agent endpoint."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    name: str
    kind: AgentKind
    environment: str = "local"
    status: AgentAvailability = AgentAvailability.REGISTERED
    protocols: list[str] = Field(default_factory=list)
    capabilities: list[Capability] = Field(default_factory=list)
    supports_conversations: bool = False
    config_detected: bool = False
    last_seen_at: datetime | None = None
    last_verified_at: datetime | None = None
    notes: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ComparisonResult(BaseModel):
    """Aggregated outcome of dispatching one task to multiple agents."""

    model_config = ConfigDict(extra="forbid")

    prompt: str
    targets: list[str]
    request_ids: dict[str, str]
    responses: dict[str, ResponseEnvelope]
    succeeded: list[str] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
