"""Compatibility tests for OpenAI Codex (CLI/IDE) and Cursor integrations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dualai.integrations import default_registry
from dualai.integrations.toml_codex import tomllib
from dualai.protocol import DualAIError


def test_codex_toml_preserves_settings_and_aliases(tmp_path: Path) -> None:
    home = tmp_path / "home"
    codex_dir = home / ".codex"
    codex_dir.mkdir(parents=True)
    cfg = codex_dir / "config.toml"
    cfg.write_text(
        'model = "gpt-5-codex"\n\n[mcp_servers.memory]\ncommand = "npx"\nargs = ["-y", "m"]\n',
        encoding="utf-8",
    )

    project = tmp_path / "proj"
    project.mkdir()

    registry = default_registry()
    adapter = registry.get("codex")
    assert registry.get("codex-ide").spec.agent_id == "codex"
    assert adapter.detect(home=home) is True

    res = adapter.install(
        "user",
        home=home,
        command="/usr/bin/python3",
        args=["-m", "dualai.mcp.server"],
    )
    assert res.verified is True
    assert res.backup_path is not None and Path(res.backup_path).exists()
    assert (home / ".agents" / "skills" / "dualai" / "SKILL.md").exists()

    parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed["model"] == "gpt-5-codex"
    assert "memory" in parsed["mcp_servers"]
    assert parsed["mcp_servers"]["dualai"]["command"] == "/usr/bin/python3"

    # Project scope
    proj_res = adapter.install("project", project_dir=project)
    assert proj_res.verified is True
    assert (project / ".codex" / "config.toml").exists()
    assert (project / ".agents" / "skills" / "dualai" / "SKILL.md").exists()

    # Uninstall leaves other server & model untouched
    removed = adapter.uninstall("user", home=home)
    assert removed.changed is True
    assert adapter.verify("user", home=home) is False
    parsed_after = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed_after["model"] == "gpt-5-codex"
    assert "memory" in parsed_after["mcp_servers"]
    assert "dualai" not in parsed_after["mcp_servers"]

    # Invalid TOML must refuse overwrite
    (project / ".codex" / "config.toml").write_text("[broken", encoding="utf-8")
    with pytest.raises(DualAIError):
        adapter.install("project", project_dir=project)


def test_cursor_user_and_project_integrations(tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = tmp_path / "repo"
    project.mkdir()

    registry = default_registry()
    adapter = registry.get("cursor")

    user_res = adapter.install("user", home=home)
    assert user_res.verified is True
    assert (home / ".cursor" / "mcp.json").exists()
    assert (home / ".cursor" / "skills" / "dualai" / "SKILL.md").exists()

    proj_res = adapter.install("project", project_dir=project)
    assert proj_res.verified is True
    data = json.loads((project / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
    assert "dualai" in data["mcpServers"]
    assert (project / ".cursor" / "skills" / "dualai" / "SKILL.md").exists()

    adapter.uninstall("project", project_dir=project)
    assert adapter.verify("project", project_dir=project) is False
