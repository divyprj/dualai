"""Compatibility tests for Gemini CLI, Windsurf, and OpenCode integrations."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from dualai.integrations import default_registry


def test_gemini_cli_settings_preserves_existing_keys(tmp_path: Path) -> None:
    home = tmp_path / "home"
    gemini_dir = home / ".gemini"
    gemini_dir.mkdir(parents=True)
    settings = gemini_dir / "settings.json"
    settings.write_text(json.dumps({"theme": "Default"}), encoding="utf-8")

    project = tmp_path / "proj"
    project.mkdir()

    adapter = default_registry().get("gemini-cli")
    res = adapter.install("user", home=home)
    assert res.verified is True
    loaded = json.loads(settings.read_text(encoding="utf-8"))
    assert loaded["theme"] == "Default"
    assert "dualai" in loaded["mcpServers"]
    assert (home / ".gemini" / "skills" / "dualai" / "SKILL.md").exists()

    proj_res = adapter.install("project", project_dir=project)
    assert proj_res.verified is True
    assert (project / ".gemini" / "settings.json").exists()
    assert (project / ".gemini" / "skills" / "dualai" / "SKILL.md").exists()


def test_windsurf_user_scope_only(tmp_path: Path) -> None:
    home = tmp_path / "home"
    adapter = default_registry().get("windsurf")
    assert adapter.resolve_mcp_config_path("project", project_dir=tmp_path) is None

    res = adapter.install("user", home=home)
    assert res.verified is True
    cfg = home / ".codeium" / "windsurf" / "mcp_config.json"
    assert cfg.exists()
    assert "dualai" in json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]
    assert (home / ".codeium" / "windsurf" / "skills" / "dualai" / "SKILL.md").exists()


def test_opencode_schema_and_native_cli_alignment(tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = tmp_path / "proj"
    project.mkdir()

    adapter = default_registry().get("opencode")
    res = adapter.install(
        "user",
        home=home,
        platform_name="linux",
        env={"XDG_CONFIG_HOME": str(home / ".xdg_cfg")},
        command="/usr/bin/python3",
        args=["-m", "dualai.mcp.server"],
    )
    assert res.verified is True
    cfg_path = home / ".xdg_cfg" / "opencode" / "opencode.json"
    assert cfg_path.exists()
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert data["mcp"]["servers"]["dualai"]["type"] == "local"
    assert data["mcp"]["servers"]["dualai"]["command"] == [
        "/usr/bin/python3",
        "-m",
        "dualai.mcp.server",
    ]
    assert (home / ".xdg_cfg" / "opencode" / "skills" / "dualai" / "SKILL.md").exists()

    # Cross-check against real `opencode mcp add` CLI if installed on this host
    opencode_bin = shutil.which("opencode")
    if opencode_bin:
        cli_proj = tmp_path / "cli_proj"
        cli_proj.mkdir()
        proc = subprocess.run(
            [
                opencode_bin,
                "mcp",
                "add",
                "dualai",
                "--",
                "/usr/bin/python3",
                "-m",
                "dualai.mcp.server",
            ],
            cwd=cli_proj,
            env={**os.environ, "HOME": str(home)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        cli_json = json.loads((cli_proj / "opencode.json").read_text(encoding="utf-8"))
        assert cli_json["mcp"]["servers"]["dualai"] == data["mcp"]["servers"]["dualai"]
