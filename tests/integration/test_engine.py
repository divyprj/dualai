"""Integration tests for DualAIEngine routing, mailboxes, conversations, and comparison."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from dualai.config import DualAIConfig, ProviderConfig, resolve_paths
from dualai.core import DualAIEngine
from dualai.protocol import (
    AgentAvailability,
    AgentNotFoundError,
    AgentUnavailableError,
    ContextItem,
    InvalidStateTransitionError,
    RequestMode,
    RequestStatus,
    SecurityViolationError,
)
from dualai.transports import HttpAgentTransport, MockTransport


def test_engine_sync_async_and_idempotency(tmp_path: Path) -> None:
    engine = DualAIEngine(base_dir=tmp_path, register_defaults=False)
    mock = MockTransport("agent-a", handler=lambda req: f"Handled {req.prompt} [{req.mode.value}]")
    engine.register_transport(mock)

    req, resp = engine.submit(
        "Audit parser",
        target="agent-a",
        source="claude-code",
        mode=RequestMode.REVIEW,
        context=[
            ContextItem(
                kind="snippet",
                title="parser.py",
                language="python",
                content="x = 1",
            )
        ],
        idempotency_key="audit-1",
    )
    assert req.status == RequestStatus.COMPLETED
    assert resp is not None
    assert resp.status == RequestStatus.COMPLETED
    assert "Handled Audit parser [review]" in resp.content

    # Re-submitting with same idempotency key does not execute twice.
    req2, resp2 = engine.submit(
        "Audit parser",
        target="agent-a",
        idempotency_key="audit-1",
    )
    assert req2.request_id == req.request_id
    assert resp2 is not None and resp2.request_id == req.request_id
    assert len(mock.received_requests) == 1

    # Concurrent calls sharing a new idempotency key still execute only once.
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=6) as pool:
        concurrent = list(
            pool.map(
                lambda _: engine.submit(
                    "Concurrent prompt",
                    target="agent-a",
                    idempotency_key="concurrent-idem",
                )[0].request_id,
                range(6),
            )
        )
    assert len(set(concurrent)) == 1
    assert len(mock.received_requests) == 2

    # Non-blocking submission completes via background worker.
    async_req, immediate_resp = engine.submit("Background task", target="agent-a", wait=False)
    assert immediate_resp is None
    engine.wait_background_tasks(timeout=3.0)
    finished_req = engine.get_request(async_req.request_id)
    finished_resp = engine.get_response(async_req.request_id)
    assert finished_req.status == RequestStatus.COMPLETED
    assert finished_resp is not None and "Background task" in finished_resp.content


def test_engine_conversation_continuity_and_unknown_target(tmp_path: Path) -> None:
    engine = DualAIEngine(base_dir=tmp_path, register_defaults=False)
    engine.register_transport(MockTransport("agent-a"))

    req1, resp1 = engine.submit("Turn 1", target="agent-a")
    assert req1.conversation_id is not None
    assert resp1 is not None
    req2, _ = engine.submit("Turn 2", target="agent-a", conversation_id=req1.conversation_id)
    assert req2.conversation_id == req1.conversation_id
    conv = engine.store.get_conversation(req1.conversation_id)
    assert conv is not None and conv.turn_count == 2

    with pytest.raises(AgentNotFoundError):
        engine.submit("Hello", target="nonexistent-agent")


def test_engine_mailbox_relay_between_agents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_home = tmp_path / "fake_home"
    (fake_home / ".cursor").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    engine = DualAIEngine(base_dir=tmp_path)

    # Configured cursor relay reports REGISTERED until an active session connects;
    # unconfigured windsurf reports UNAVAILABLE.
    cursor_status = engine.get_agent_status("cursor")
    assert cursor_status.status == AgentAvailability.REGISTERED
    windsurf_status = engine.get_agent_status("windsurf")
    assert windsurf_status.status == AgentAvailability.UNAVAILABLE

    with pytest.raises(AgentUnavailableError):
        engine.submit("Review this", target="cursor", source="claude-code", wait=True)

    # Queuing asynchronously succeeds even while cursor is offline.
    queued_req, queued_resp = engine.submit(
        "Async review",
        target="cursor",
        source="claude-code",
        wait=False,
    )
    assert queued_req.status == RequestStatus.QUEUED
    assert queued_resp is None

    # Register active cursor relay session and answer pending item.
    reg = engine.register_session("cursor", name="Cursor Session")
    assert reg.status == AgentAvailability.ACTIVELY_RESPONSIVE

    claimed = engine.poll_inbox("cursor", claim=True)
    assert len(claimed) == 1
    assert claimed[0].request_id == queued_req.request_id

    engine.submit_response(
        queued_req.request_id,
        responder_agent="cursor",
        content="Looks clean with minor naming polish.",
    )
    done_resp = engine.get_response(queued_req.request_id)
    assert done_resp is not None
    assert done_resp.status == RequestStatus.COMPLETED
    assert "Looks clean" in done_resp.content

    # Synchronous wait against active relay session succeeds via background responder.
    def _worker() -> None:
        for _ in range(40):
            inbox = engine.poll_inbox("cursor", claim=True)
            if inbox:
                engine.submit_response(
                    inbox[0].request_id,
                    responder_agent="cursor",
                    content=f"Live reply to: {inbox[0].prompt}",
                )
                return
            time.sleep(0.05)

    worker_thread = threading.Thread(target=_worker, daemon=True)
    worker_thread.start()
    live_req, live_resp = engine.submit(
        "Need live feedback",
        target="cursor",
        source="antigravity",
        timeout_seconds=5,
        wait=True,
    )
    worker_thread.join(timeout=2.0)
    assert live_req.status == RequestStatus.COMPLETED
    assert live_resp is not None and "Live reply to: Need live feedback" in live_resp.content
    assert live_req.conversation_id is not None
    conv = engine.store.get_conversation(live_req.conversation_id)
    assert conv is not None and conv.turn_count == 1

    # Unauthorized responder cannot complete another agent's request.
    q2, _ = engine.submit("Cursor task", target="cursor", wait=False)
    with pytest.raises(SecurityViolationError):
        engine.submit_response(q2.request_id, responder_agent="windsurf", content="hijack")

    # Cancelling q2 prevents late submit_response from overwriting CANCELLED.
    engine.cancel_request(q2.request_id)
    with pytest.raises(InvalidStateTransitionError):
        engine.submit_response(q2.request_id, responder_agent="cursor", content="late")
    assert engine.get_response(q2.request_id) is not None
    assert engine.get_response(q2.request_id).status == RequestStatus.CANCELLED  # type: ignore[union-attr]


def test_provider_config_ollama_style_disabled_builtins_and_cwd_dualai(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = tmp_path / "workspace"
    (proj / ".dualai").mkdir(parents=True)
    monkeypatch.chdir(proj)
    monkeypatch.delenv("DUALAI_HOME", raising=False)
    monkeypatch.delenv("DUALAI_STATE_DIR", raising=False)
    monkeypatch.delenv("DUALAI_CONFIG", raising=False)

    resolved = resolve_paths()
    assert resolved.config_dir == (proj / ".dualai").resolve()

    cfg = DualAIConfig(
        providers={
            "ollama": ProviderConfig(
                kind="http",
                enabled=True,
                base_url="http://localhost:11434",
                model="qwen2.5",
            ),
            "claude": ProviderConfig(kind="cli", enabled=False),
        }
    )
    engine = DualAIEngine(config=cfg, paths=resolved)
    ollama = engine.get_transport("ollama")
    assert isinstance(ollama, HttpAgentTransport)
    assert ollama.api_style == "ollama"
    assert engine.get_transport("claude") is None


def test_engine_compare_and_cancel(tmp_path: Path) -> None:
    engine = DualAIEngine(base_dir=tmp_path, register_defaults=False)
    engine.register_transport(MockTransport("alpha", handler=lambda r: f"Alpha: {r.prompt}"))
    engine.register_transport(MockTransport("beta", handler=lambda r: f"Beta: {r.prompt}"))
    engine.register_transport(MockTransport("broken", fail_with="Upstream down"))

    cmp = engine.compare("Compare designs", targets=["alpha", "beta", "broken"])
    assert cmp.succeeded == ["alpha", "beta"]
    assert cmp.failed == ["broken"]
    assert cmp.responses["alpha"].content == "Alpha: Compare designs"
    assert cmp.responses["broken"].status == RequestStatus.FAILED

    # Cancellation of queued mailbox request.
    engine2 = DualAIEngine(base_dir=tmp_path / "m2")
    qreq, _ = engine2.submit("Cancel me", target="windsurf", wait=False)
    cancelled = engine2.cancel_request(qreq.request_id)
    assert cancelled.status == RequestStatus.CANCELLED
    cancel_resp = engine2.get_response(qreq.request_id)
    assert cancel_resp is not None and cancel_resp.status == RequestStatus.CANCELLED


def test_cli_provider_override_preserves_builtin_input_mode_and_opencode_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dualai.transports import CliAgentTransport

    cfg = DualAIConfig(
        providers={
            "opencode": ProviderConfig(
                kind="cli",
                enabled=True,
                command="opencode",
                args=["run", "-m", "opencode/deepseek-v4.1-flash-free", "--format", "json"],
                json_output=True,
            )
        }
    )
    engine = DualAIEngine(config=cfg, base_dir=tmp_path / "override")
    oc = engine.get_transport("opencode")
    assert isinstance(oc, CliAgentTransport)
    assert oc.spec.input_mode == "arg"
    assert oc.spec.base_args == (
        "run",
        "-m",
        "opencode/deepseek-v4.1-flash-free",
        "--format",
        "json",
    )
    assert oc.spec.json_output is True

    monkeypatch.setenv("OPENCODE_MODEL", "opencode/big-pickle")
    env_engine = DualAIEngine(base_dir=tmp_path / "env_only")
    oc_env = env_engine.get_transport("opencode")
    assert isinstance(oc_env, CliAgentTransport)
    assert oc_env.spec.base_args == ("run", "-m", "opencode/big-pickle")
    assert oc_env.spec.input_mode == "arg"
