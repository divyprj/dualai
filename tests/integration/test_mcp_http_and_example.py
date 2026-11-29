"""Tests for MCP Streamable HTTP ASGI setup and runnable Python example."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from dualai.mcp.server import create_mcp_server


def test_mcp_streamable_http_app_builds(tmp_path: Path) -> None:
    server = create_mcp_server(base_dir=tmp_path)
    app = server.streamable_http_app()
    assert app is not None


def test_python_client_example_runs(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    example = repo_root / "examples" / "python_client_example.py"
    env = os.environ.copy()
    env["DUALAI_HOME"] = str(tmp_path / "home")
    env["PYTHONPATH"] = str(repo_root / "src")
    proc = subprocess.run(
        [sys.executable, str(example)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Success=True" in proc.stdout
    assert "Echo (architecture):" in proc.stdout
