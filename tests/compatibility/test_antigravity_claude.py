"""Compatibility tests for Google Antigravity and Claude Code adapters plus SKILL.md."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from dualai.cli.main import main
from dualai.integrations import (
    default_registry,
    load_skill_markdown,
    validate_skill_markdown,
)
from dualai.protocol import DualAIError


def test_canonical_skill_markdown_validates_agentskills_spec() -> None:
    content = load_skill_markdown()
    meta = validate_skill_markdown(content)
    assert meta["name"] == "dualai"
    assert isinstance(meta["description"], str) and len(meta["description"]) <= 1024


def test_antigravity_install_preserves_existing_servers_and_uninstalls(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    existing_cfg = cfg_dir / "mcp_config.json"
    existing_cfg.write_text(
        json.dumps({"mcpServers": {"other-tool": {"command": "node", "args": ["x.js"]}}}),
        encoding="utf-8",
    )

    registry = default_registry()
    adapter = registry.get("antigravity")
    assert adapter.detect(home=home) is True

    dry = adapter.install("user", home=home, dry_run=True)
    assert dry.dry_run is True
    assert not (cfg_dir / "skills" / "dualai" / "SKILL.md").exists()

    res = adapter.install(
        "user",
        home=home,
        command="/usr/bin/python3",
        args=["-m", "dualai.mcp.server"],
    )
    assert res.changed is True
    assert res.backup_path is not None and Path(res.backup_path).exists()
    assert adapter.verify("user", home=home) is True

    written = json.loads(existing_cfg.read_text(encoding="utf-8"))
    assert "other-tool" in written["mcpServers"]
    assert written["mcpServers"]["dualai"]["command"] == "/usr/bin/python3"
    assert (cfg_dir / "skills" / "dualai" / "SKILL.md").exists()

    # Legacy path fallback when only ~/.gemini/antigravity exists
    legacy_home = tmp_path / "legacy_home"
    legacy_cfg = legacy_home / ".gemini" / "antigravity" / "mcp_config.json"
    legacy_cfg.parent.mkdir(parents=True)
    legacy_cfg.write_text("{}", encoding="utf-8")
    assert adapter.resolve_mcp_config_path("user", home=legacy_home) == legacy_cfg

    # Uninstall leaves other-tool intact
    removed = adapter.uninstall("user", home=home)
    assert removed.changed is True
    assert adapter.verify("user", home=home) is False
    after = json.loads(existing_cfg.read_text(encoding="utf-8"))
    assert "other-tool" in after["mcpServers"]
    assert "dualai" not in after["mcpServers"]


def test_claude_code_user_and_project_integrations(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    claude_json = home / ".claude.json"
    claude_json.write_text(json.dumps({"numStartups": 7}), encoding="utf-8")

    project = tmp_path / "repo"
    project.mkdir()

    registry = default_registry()
    adapter = registry.get("claude-code")

    res_user = adapter.install("user", home=home)
    assert res_user.verified is True
    data_user = json.loads(claude_json.read_text(encoding="utf-8"))
    assert data_user["numStartups"] == 7
    assert data_user["mcpServers"]["dualai"]["type"] == "stdio"
    assert (home / ".claude" / "skills" / "dualai" / "SKILL.md").exists()

    res_proj = adapter.install("project", project_dir=project)
    assert res_proj.verified is True
    assert (project / ".mcp.json").exists()
    assert (project / ".claude" / "skills" / "dualai" / "SKILL.md").exists()

    # Corrupted JSON must raise instead of silently overwriting
    (project / ".mcp.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(DualAIError):
        adapter.install("project", project_dir=project)


def test_cli_integrate_list_and_show(tmp_path: Path, capsys: Any) -> None:
    assert main(["integrate", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    ids = {row["agent_id"] for row in listed}
    assert {"antigravity", "claude-code"}.issubset(ids)

    assert main(["integrate", "show", "claude-code", "--scope", "project", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["config_path"].endswith(".mcp.json")

    # Standalone binary --command should not append ['-m', 'dualai.mcp.server']
    assert main(
        ["integrate", "show", "claude-code", "--command", "dualai-mcp", "--json"]
    ) == 0
    shown_bin = json.loads(capsys.readouterr().out)
    snippet = json.loads(shown_bin["snippet"])
    assert snippet["mcpServers"]["dualai"]["command"] == "dualai-mcp"
    assert snippet["mcpServers"]["dualai"]["args"] == []

    # Empty home without claude binary or ~/.claude dir must NOT falsely detect claude-code
    empty_home = tmp_path / "empty_home"
    empty_home.mkdir()
    adapter = default_registry().get("claude-code")
    assert adapter.detect(home=empty_home, project_dir=tmp_path, which_fn=lambda _: None) is False
    (empty_home / ".claude").mkdir()
    assert adapter.detect(home=empty_home, project_dir=tmp_path, which_fn=lambda _: None) is True
