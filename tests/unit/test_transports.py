"""Unit tests for CLI, HTTP, and browser-discovery transport modules."""

from __future__ import annotations

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from dualai.protocol import (
    AgentAvailability,
    RequestEnvelope,
    RequestStatus,
    SecurityViolationError,
)
from dualai.transports import CliAgentSpec, CliAgentTransport, HttpAgentTransport
from dualai.transports.browser_discovery import discover_browser


def test_cli_transport_probe_and_execution(monkeypatch: Any) -> None:
    spec = CliAgentSpec(
        agent_id="custom-cli",
        name="Custom CLI",
        executable="custom-cli-tool",
        base_args=("--plain",),
        input_mode="stdin",
    )
    transport = CliAgentTransport(spec)

    monkeypatch.setattr("shutil.which", lambda _: None)
    assert transport.probe().status == AgentAvailability.UNAVAILABLE

    monkeypatch.setattr("shutil.which", lambda _: "/usr/local/bin/custom-cli-tool")
    assert transport.probe().status == AgentAvailability.AVAILABLE

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd == ["/usr/local/bin/custom-cli-tool", "--plain"]
        assert "Analyze X" in (kwargs.get("input") or "")
        return subprocess.CompletedProcess(cmd, 0, stdout="CLI response OK", stderr="")

    monkeypatch.setattr("subprocess.run", _fake_run)
    req = RequestEnvelope(target_agent="custom-cli", prompt="Analyze X")
    resp = transport.execute(req)
    assert resp.status == RequestStatus.COMPLETED
    assert resp.content == "CLI response OK"


def test_cli_transport_handles_timeout_and_nonzero(monkeypatch: Any) -> None:
    spec = CliAgentSpec(
        agent_id="slow-cli",
        name="Slow CLI",
        executable="slow-cli",
        base_args=("run",),
        input_mode="arg",
    )
    transport = CliAgentTransport(spec)
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/slow-cli")

    def _timeout_run(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="slow-cli", timeout=5)

    monkeypatch.setattr("subprocess.run", _timeout_run)
    req = RequestEnvelope(target_agent="slow-cli", prompt="Run task", timeout_seconds=5)
    resp = transport.execute(req)
    assert resp.status == RequestStatus.TIMED_OUT
    assert resp.error is not None and resp.error.code == "request_timeout"


def test_http_transport_roundtrip_with_local_server() -> None:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/api/tags":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"models":[]}')
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            reply = {"message": {"content": f"HTTP reply for: {body['messages'][0]['content']}"}}
            self.wfile.write(json.dumps(reply).encode("utf-8"))

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        transport = HttpAgentTransport(
            "ollama",
            name="Local Ollama",
            base_url=f"http://127.0.0.1:{port}",
            model="test-model",
            api_style="ollama",
        )
        probe_rec = transport.probe()
        assert probe_rec.status == AgentAvailability.ACTIVELY_RESPONSIVE

        req = RequestEnvelope(target_agent="ollama", prompt="Ping")
        resp = transport.execute(req)
        assert resp.status == RequestStatus.COMPLETED
        assert "HTTP reply for: Ping" in resp.content
    finally:
        server.shutdown()
        server.server_close()


def test_browser_discovery_across_windows_macos_linux() -> None:
    win_brave = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
    win_found = discover_browser(
        platform_name="win32",
        exists_fn=lambda p: p == win_brave,
        which_fn=lambda _: None,
    )
    assert win_found.name == "Brave"
    assert str(win_found.executable_path) == win_brave

    mac_chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    mac_found = discover_browser(
        platform_name="darwin",
        exists_fn=lambda p: p == mac_chrome,
        which_fn=lambda _: None,
    )
    assert mac_found.name == "Chrome"
    assert isinstance(mac_found.executable_path, Path)

    linux_found = discover_browser(
        platform_name="linux",
        exists_fn=lambda p: p == "/usr/bin/google-chrome",
        which_fn=lambda _: None,
    )
    assert linux_found.name == "Chrome"


def test_http_transport_rejects_non_http_schemes() -> None:
    with pytest.raises(SecurityViolationError):
        HttpAgentTransport(
            "bad",
            name="Bad",
            base_url="file:///etc/passwd",
            model="m",
        )


def test_cli_transport_arg_separator_and_windows_cmd_shim_guard(monkeypatch: Any) -> None:
    spec = CliAgentSpec(
        agent_id="opencode",
        name="OpenCode",
        executable="opencode",
        base_args=("run",),
        input_mode="arg",
    )
    transport = CliAgentTransport(spec)

    # Leading '-' prompt gets '--' separator so it cannot be parsed as a flag.
    monkeypatch.setattr("shutil.which", lambda _: "/usr/local/bin/opencode")
    seen_cmd: list[str] = []

    def _capture_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen_cmd.extend(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="OK", stderr="")

    monkeypatch.setattr("subprocess.run", _capture_run)
    ok_resp = transport.execute(RequestEnvelope(target_agent="opencode", prompt="--help"))
    assert ok_resp.status == RequestStatus.COMPLETED
    assert seen_cmd == ["/usr/local/bin/opencode", "run", "--", "--help"]

    # Windows .cmd wrapper refuses multiline/metacharacter positional prompt args.
    monkeypatch.setattr("shutil.which", lambda _: r"C:\tools\opencode.cmd")
    bad_resp = transport.execute(
        RequestEnvelope(target_agent="opencode", prompt="line1\n& calc.exe")
    )
    assert bad_resp.status == RequestStatus.FAILED
    assert bad_resp.error is not None
    assert bad_resp.error.code == "cmd_shim_unsafe_arg"


def test_http_transport_ollama_auto_selects_installed_model_and_handles_empty() -> None:
    models_payload: dict[str, Any] = {
        "models": [{"name": "nomic-embed-text:latest"}, {"name": "r1:latest"}]
    }
    captured_models: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/api/tags":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(models_payload).encode("utf-8"))
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured_models.append(body["model"])
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": "Auto OK"}}).encode("utf-8"))

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        transport = HttpAgentTransport(
            "ollama",
            name="Ollama Local HTTP",
            base_url=f"http://127.0.0.1:{port}",
            model="llama3.2",
            api_style="ollama",
            auto_select_model=True,
        )
        probe_rec = transport.probe()
        assert probe_rec.status == AgentAvailability.ACTIVELY_RESPONSIVE
        assert "model=r1:latest" in probe_rec.notes
        assert probe_rec.metadata["model"] == "r1:latest"

        resp = transport.execute(RequestEnvelope(target_agent="ollama", prompt="Ping"))
        assert resp.status == RequestStatus.COMPLETED
        assert resp.content == "Auto OK"
        assert captured_models == ["r1:latest"]

        models_payload["models"] = []
        empty_probe = transport.probe()
        assert empty_probe.status == AgentAvailability.UNAVAILABLE
        assert "no models are installed" in empty_probe.notes
        empty_resp = transport.execute(RequestEnvelope(target_agent="ollama", prompt="Ping"))
        assert empty_resp.status == RequestStatus.FAILED
        assert empty_resp.error is not None
        assert empty_resp.error.code == "model_not_installed"
    finally:
        server.shutdown()
        server.server_close()


def test_cli_transport_extracts_opencode_ndjson_and_strips_ansi(monkeypatch: Any) -> None:
    spec = CliAgentSpec(
        agent_id="opencode",
        name="OpenCode",
        executable="opencode",
        base_args=("run", "--format", "json"),
        input_mode="arg",
        json_output=True,
    )
    transport = CliAgentTransport(spec)
    monkeypatch.setattr("shutil.which", lambda _: "/usr/local/bin/opencode")

    ndjson_stdout = "\n".join(
        [
            '{"type":"step_start","part":{"type":"step-start"}}',
            '{"type":"text","part":{"type":"text","text":"\\u001b[32mPONG\\u001b[0m"}}',
            '{"type":"step_finish","part":{"type":"step-finish"}}',
        ]
    )

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=ndjson_stdout, stderr="")

    monkeypatch.setattr("subprocess.run", _fake_run)
    resp = transport.execute(RequestEnvelope(target_agent="opencode", prompt="Ping"))
    assert resp.status == RequestStatus.COMPLETED
    assert resp.content == "PONG"
