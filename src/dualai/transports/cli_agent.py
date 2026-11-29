"""Headless CLI agent transport for external CLI coding assistants."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Literal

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
from dualai.security.guard import redact_secrets, sanitize_untrusted_text
from dualai.transports.base import AgentTransport

_CMD_SHIM_UNSAFE_CHARS = frozenset('&|><^%!"\r\n')


@dataclass(frozen=True)
class CliAgentSpec:
    """Declarative invocation contract for a headless CLI agent binary."""

    agent_id: str
    name: str
    executable: str
    base_args: tuple[str, ...]
    input_mode: Literal["stdin", "arg"] = "stdin"
    capabilities: tuple[Capability, ...] = (
        Capability.CHAT,
        Capability.CODE_REVIEW,
        Capability.ARCHITECTURE_REVIEW,
        Capability.RESEARCH,
        Capability.DEBUGGING,
    )
    json_output: bool = False
    extra_env: dict[str, str] = field(default_factory=dict)


BUILTIN_CLI_SPECS: tuple[CliAgentSpec, ...] = (
    CliAgentSpec(
        agent_id="opencode",
        name="OpenCode CLI",
        executable="opencode",
        base_args=("run",),
        input_mode="arg",
    ),
    CliAgentSpec(
        agent_id="claude",
        name="Claude Code CLI",
        executable="claude",
        base_args=("-p", "--output-format", "text"),
        input_mode="stdin",
    ),
    CliAgentSpec(
        agent_id="codex",
        name="OpenAI Codex CLI",
        executable="codex",
        base_args=("exec", "-"),
        input_mode="stdin",
    ),
    CliAgentSpec(
        agent_id="gemini",
        name="Gemini CLI",
        executable="gemini",
        base_args=("-p", ""),
        input_mode="stdin",
    ),
)


class CliAgentTransport(AgentTransport):
    """Executes non-interactive CLI AI tools safely via `subprocess.run(shell=False)`."""

    def __init__(self, spec: CliAgentSpec) -> None:
        self.spec = spec
        self.agent_id = spec.agent_id

    def resolve_executable(self) -> str | None:
        """Locate the CLI executable on PATH across POSIX and Windows."""
        return shutil.which(self.spec.executable)

    def probe(self) -> AgentRecord:
        resolved = self.resolve_executable()
        now = utc_now()
        if resolved is None:
            return AgentRecord(
                agent_id=self.agent_id,
                name=self.spec.name,
                kind=AgentKind.CLI,
                environment="cli",
                status=AgentAvailability.UNAVAILABLE,
                protocols=["cli-headless"],
                capabilities=list(self.spec.capabilities),
                supports_conversations=False,
                config_detected=False,
                last_verified_at=now,
                notes=f"Executable '{self.spec.executable}' not found on PATH.",
            )
        return AgentRecord(
            agent_id=self.agent_id,
            name=self.spec.name,
            kind=AgentKind.CLI,
            environment="cli",
            status=AgentAvailability.AVAILABLE,
            protocols=["cli-headless"],
            capabilities=list(self.spec.capabilities),
            supports_conversations=False,
            config_detected=True,
            last_verified_at=now,
            notes=f"Executable found at '{resolved}'.",
            metadata={"executable": resolved},
        )

    def _build_command(self, executable: str, prompt_text: str) -> tuple[list[str], str | None]:
        cmd = [executable, *self.spec.base_args]
        if self.spec.input_mode == "arg":
            if executable.lower().endswith((".cmd", ".bat")) and any(
                ch in _CMD_SHIM_UNSAFE_CHARS for ch in prompt_text
            ):
                raise SecurityViolationError(
                    f"Refusing to pass multiline or shell-metacharacter prompt as positional arg "
                    f"to Windows batch wrapper '{executable}'."
                )
            if "--" not in self.spec.base_args:
                cmd.append("--")
            cmd.append(prompt_text)
            return cmd, None
        return cmd, prompt_text

    def _extract_output(self, stdout: str) -> str:
        raw = sanitize_untrusted_text(stdout).strip()
        if not raw:
            return ""
        if self.spec.json_output:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for key in ("result", "content", "text", "response", "output"):
                        val = parsed.get(key)
                        if isinstance(val, str):
                            return sanitize_untrusted_text(val).strip()
            except json.JSONDecodeError:
                pass

        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if lines and lines[0].startswith("{"):
            events: list[dict[str, object]] = []
            all_json_dicts = True
            for line in lines:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    all_json_dicts = False
                    break
                if not isinstance(item, dict):
                    all_json_dicts = False
                    break
                events.append(item)

            if all_json_dicts and events:
                chunks: list[str] = []
                is_stream_format = self.spec.json_output or any(
                    isinstance(ev.get("part"), dict)
                    or ev.get("type") in {"step_start", "text", "step_finish"}
                    for ev in events
                )
                if is_stream_format:
                    for ev in events:
                        part = ev.get("part")
                        if isinstance(part, dict) and ev.get("type") == "text":
                            part_text = part.get("text")
                            if isinstance(part_text, str) and part_text.strip():
                                chunks.append(part_text.strip())
                            continue
                        if ev.get("type") == "text" and isinstance(ev.get("text"), str):
                            chunks.append(str(ev["text"]).strip())
                            continue
                        if "type" not in ev:
                            for key in ("result", "content", "text", "response", "output"):
                                val = ev.get(key)
                                if isinstance(val, str) and val.strip():
                                    chunks.append(val.strip())
                                    break
                    return sanitize_untrusted_text("\n".join(chunks)).strip()
        return raw

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        start = time.monotonic()
        executable = self.resolve_executable()
        if executable is None:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="executable_not_found",
                    message=f"CLI executable '{self.spec.executable}' is not installed on PATH.",
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        prompt_text = build_prompt_text(request)
        try:
            cmd, stdin_data = self._build_command(executable, prompt_text)
        except SecurityViolationError as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="cmd_shim_unsafe_arg",
                    message=str(exc),
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        env = os.environ.copy()
        env.update(self.spec.extra_env)

        try:
            proc = subprocess.run(
                cmd,
                input=stdin_data,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=request.timeout_seconds,
                shell=False,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.TIMED_OUT,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="request_timeout",
                    message=(
                        f"CLI command '{self.spec.executable}' timed out "
                        f"after {request.timeout_seconds}s."
                    ),
                    retryable=True,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        except OSError as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="subprocess_error",
                    message=redact_secrets(str(exc)),
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        latency_ms = int((time.monotonic() - start) * 1000)
        if proc.returncode != 0:
            err_msg = redact_secrets((proc.stderr or proc.stdout or "").strip())
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="cli_nonzero_exit",
                    message=(
                        f"'{self.spec.executable}' exited with code "
                        f"{proc.returncode}: {err_msg[:500]}"
                    ),
                    retryable=True,
                    details={"returncode": proc.returncode},
                ),
                latency_ms=latency_ms,
            )

        output = self._extract_output(proc.stdout)
        if not output:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="empty_response",
                    message=(
                        f"'{self.spec.executable}' exited cleanly "
                        "but returned empty output."
                    ),
                    retryable=True,
                ),
                latency_ms=latency_ms,
            )

        return ResponseEnvelope(
            request_id=request.request_id,
            responder_agent=self.agent_id,
            status=RequestStatus.COMPLETED,
            content=output,
            format="markdown",
            conversation_id=request.conversation_id,
            latency_ms=latency_ms,
        )
