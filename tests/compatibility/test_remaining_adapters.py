"""Compatibility tests for remaining adapters across Linux, Windows, and macOS paths."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from dualai.integrations import default_registry


def test_claude_desktop_paths_and_install_across_oses(tmp_path: Path) -> None:
    home = tmp_path / "home"
    adapter = default_registry().get("claude-desktop")

    win_path = adapter.resolve_mcp_config_path(
        "user",
        home=home,
        platform_name="win32",
        env={"APPDATA": str(tmp_path / "AppData" / "Roaming")},
    )
    assert win_path == tmp_path / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"

    mac_path = adapter.resolve_mcp_config_path("user", home=home, platform_name="darwin")
    expected_mac = (
        home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    )
    assert mac_path == expected_mac

    linux_res = adapter.install(
        "user",
        home=home,
        platform_name="linux",
        env={"XDG_CONFIG_HOME": str(tmp_path / "xdg_cfg")},
    )
    assert linux_res.verified is True
    linux_cfg = tmp_path / "xdg_cfg" / "Claude" / "claude_desktop_config.json"
    assert "dualai" in json.loads(linux_cfg.read_text(encoding="utf-8"))["mcpServers"]


def test_vscode_and_github_copilot_formats(tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = tmp_path / "repo"
    project.mkdir()

    registry = default_registry()
    vscode = registry.get("vscode-copilot")
    assert registry.get("vscode").spec.agent_id == "vscode-copilot"

    res_proj = vscode.install("project", project_dir=project)
    assert res_proj.verified is True
    vs_data = json.loads((project / ".vscode" / "mcp.json").read_text(encoding="utf-8"))
    assert vs_data["servers"]["dualai"]["type"] == "stdio"

    copilot = registry.get("github-copilot")
    assert registry.get("copilot").spec.agent_id == "github-copilot"
    res_user = copilot.install("user", home=home, env={})
    assert res_user.verified is True
    cp_data = json.loads((home / ".copilot" / "mcp-config.json").read_text(encoding="utf-8"))
    assert "dualai" in cp_data["mcpServers"]


def test_cline_and_roo_code_install_and_uninstall(tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = tmp_path / "repo"
    project.mkdir()

    registry = default_registry()
    cline = registry.get("cline")
    cline_res = cline.install("user", home=home, platform_name="linux", env={})
    assert cline_res.verified is True
    assert "saoudrizwan.claude-dev" in str(cline_res.config_path)

    roo = registry.get("roo-code")
    roo_proj = roo.install("project", project_dir=project)
    assert roo_proj.verified is True
    assert (project / ".roo" / "mcp.json").exists()

    roo_user = roo.install("user", home=home, platform_name="darwin", env={})
    assert roo_user.verified is True
    assert "rooveterinaryinc.roo-cline" in str(roo_user.config_path)

    cline.uninstall("user", home=home, platform_name="linux", env={})
    assert cline.verify("user", home=home, platform_name="linux", env={}) is False


def test_continue_yaml_preserves_existing_models_and_servers(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cont_dir = home / ".continue"
    cont_dir.mkdir(parents=True)
    cfg = cont_dir / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "name": "My Continue",
                "models": [{"name": "local", "provider": "ollama", "model": "llama3"}],
                "mcpServers": [{"name": "sqlite", "command": "uvx", "args": ["mcp-server-sqlite"]}],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    project = tmp_path / "proj"
    project.mkdir()

    adapter = default_registry().get("continue")
    user_res = adapter.install(
        "user",
        home=home,
        command="/usr/bin/python3",
        args=["-m", "dualai.mcp.server"],
    )
    assert user_res.verified is True
    loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert len(loaded["models"]) == 1
    names = [entry["name"] for entry in loaded["mcpServers"]]
    assert names == ["sqlite", "dualai"]

    proj_res = adapter.install("project", project_dir=project)
    assert proj_res.verified is True
    assert (project / ".continue" / "mcpServers" / "dualai.yaml").exists()

    removed = adapter.uninstall("user", home=home)
    assert removed.changed is True
    assert adapter.verify("user", home=home) is False
    loaded_after = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert [entry["name"] for entry in loaded_after["mcpServers"]] == ["sqlite"]
