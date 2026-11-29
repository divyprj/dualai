"""Unit tests for DualAI protocol schemas, validation, and lifecycle state transitions."""

from __future__ import annotations

import pytest

from dualai.protocol import (
    TERMINAL_STATUSES,
    AgentAvailability,
    ContextItem,
    ProtocolValidationError,
    RequestEnvelope,
    RequestMode,
    RequestStatus,
    ResponseEnvelope,
    can_transition,
)


def test_request_envelope_defaults_and_validation() -> None:
    req = RequestEnvelope(target_agent="chatgpt", prompt="Review consensus logic")
    assert req.request_id.startswith("req_")
    assert req.status == RequestStatus.QUEUED
    assert req.mode == RequestMode.STANDARD
    assert req.schema_version == "2.0"

    with pytest.raises(ProtocolValidationError):
        RequestEnvelope(target_agent="chatgpt", prompt="   ")

    with pytest.raises(ProtocolValidationError):
        RequestEnvelope(target_agent="../etc/passwd", prompt="hi")


def test_response_envelope_marks_untrusted_by_default() -> None:
    resp = ResponseEnvelope(
        request_id="req_1234",
        responder_agent="codex",
        status=RequestStatus.COMPLETED,
        content="All checks passed.",
    )
    assert resp.untrusted is True


def test_lifecycle_transitions_enforce_terminal_immutability() -> None:
    assert can_transition(RequestStatus.QUEUED, RequestStatus.RUNNING)
    assert can_transition(RequestStatus.RUNNING, RequestStatus.COMPLETED)
    assert can_transition(RequestStatus.QUEUED, RequestStatus.CANCELLED)

    for terminal in TERMINAL_STATUSES:
        for nxt in RequestStatus:
            assert not can_transition(terminal, nxt)


def test_context_item_and_availability_enums() -> None:
    item = ContextItem(kind="snippet", title="auth.py", language="python", content="def f(): pass")
    assert item.kind == "snippet"
    assert AgentAvailability.REGISTERED != AgentAvailability.ACTIVELY_RESPONSIVE
