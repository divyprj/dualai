"""Integration tests for the DualAI CLI and backward-compatible file watcher."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from dualai.cli.main import main
from dualai.cli.watcher import process_bridge_once
from dualai.core import DualAIEngine
from dualai.transports import MockTransport


def test_cli_commands_and_json_output(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setenv("DUALAI_ENABLE_MOCK", "1")
    base = str(tmp_path / "dualai_cli")

    assert main(["--base-dir", base, "doctor", "--json"]) == 0
    doctor = json.loads(capsys.readouterr().out)
    assert doctor["dependencies"]["mcp"] is True

    assert main(["--base-dir", base, "agents", "--json"]) == 0
    agents = json.loads(capsys.readouterr().out)
    assert any(a["agent_id"] == "mock" for a in agents)

    assert main(["--base-dir", base, "ask", "mock", "Hello", "CLI", "--json"]) == 0
    asked = json.loads(capsys.readouterr().out)
    req_id = asked["request"]["request_id"]
    assert asked["response"]["status"] == "completed"
    assert "Hello CLI" in asked["response"]["content"]

    assert main(["--base-dir", base, "request", "get", req_id, "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["request"]["request_id"] == req_id

    assert main(["--base-dir", base, "compare", "Compare", "CLI", "--targets", "mock"]) == 0
    cmp_out = capsys.readouterr().out
    assert "UNTRUSTED DATA" in cmp_out

    # Relay workflow through CLI inbox subcommands
    assert main(["--base-dir", base, "inbox", "register", "cursor", "--json"]) == 0
    capsys.readouterr()

    assert (
        main(["--base-dir", base, "ask", "cursor", "Check", "diff", "--async", "--json"])
        == 0
    )
    queued = json.loads(capsys.readouterr().out)
    q_id = queued["request"]["request_id"]

    assert main(["--base-dir", base, "inbox", "poll", "cursor", "--claim", "--json"]) == 0
    polled = json.loads(capsys.readouterr().out)
    assert len(polled) == 1 and polled[0]["request_id"] == q_id

    assert (
        main(
            [
                "--base-dir",
                base,
                "inbox",
                "reply",
                q_id,
                "--agent",
                "cursor",
                "Diff",
                "looks",
                "good",
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert main(["--base-dir", base, "request", "get", q_id, "--json"]) == 0
    replied = json.loads(capsys.readouterr().out)
    assert replied["response"]["content"] == "Diff looks good"


def test_cli_subprocess_entrypoint(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["DUALAI_HOME"] = str(tmp_path / "home")
    env["DUALAI_ENABLE_MOCK"] = "1"
    src_path = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONPATH"] = src_path + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

    proc = subprocess.run(
        [sys.executable, "-m", "dualai.cli.main", "status", "--json"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["agents_total"] >= 1


def test_legacy_bridge_watcher_skips_placeholder_and_processes_once(tmp_path: Path) -> None:
    engine = DualAIEngine(base_dir=tmp_path / "state", register_defaults=False)
    engine.register_transport(MockTransport("chatgpt"))
    bridge = tmp_path / "bridge"
    bridge.mkdir()

    (bridge / "prompt.md").write_text("# Dual-AI Prompt Buffer\n\nEnter your prompt here.\n")
    digest, ran = process_bridge_once(engine, bridge, target="chatgpt")
    assert ran is False
    assert digest is None

    (bridge / "prompt.md").write_text("deep: Summarizeraft consensus", encoding="utf-8")
    digest, ran = process_bridge_once(engine, bridge, target="chatgpt", last_digest=digest)
    assert ran is True
    assert digest is not None
    report = (bridge / "report.md").read_text(encoding="utf-8")
    assert "Echo (deep):" in report

    # Same file content is not re-processed endlessly.
    digest2, ran2 = process_bridge_once(engine, bridge, target="chatgpt", last_digest=digest)
    assert ran2 is False
    assert digest2 == digest
