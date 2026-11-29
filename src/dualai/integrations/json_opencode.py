"""OpenCode (`opencode.json`) MCP integration adapter."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dualai.integrations.base import (
    AgentIntegrationAdapter,
    AgentIntegrationSpec,
    IntegrationResult,
    IntegrationScope,
    resolve_mcp_command_and_args,
)
from dualai.protocol.errors import DualAIError
from dualai.storage.atomic import atomic_write_json


class OpenCodeAdapter(AgentIntegrationAdapter):
    """Manages `mcp.servers.<name>` in `~/.config/opencode/opencode.json` or `./opencode.json`."""

    def __init__(self, spec: AgentIntegrationSpec) -> None:
        self.spec = spec

    def resolve_mcp_config_path(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        if scope == "project":
            return self._project(project_dir) / "opencode.json"
        env_map = self._env(env)
        plat = self._platform(platform_name)
        resolved_home = self._home(home)
        if not plat.startswith("win") and env_map.get("XDG_CONFIG_HOME"):
            cfg_base = Path(env_map["XDG_CONFIG_HOME"]).expanduser()
        else:
            cfg_base = resolved_home / ".config"
        return cfg_base / "opencode" / "opencode.json"

    def resolve_skill_dir(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        if scope == "project":
            return self._project(project_dir) / ".opencode" / "skills"
        env_map = self._env(env)
        plat = self._platform(platform_name)
        resolved_home = self._home(home)
        if not plat.startswith("win") and env_map.get("XDG_CONFIG_HOME"):
            cfg_base = Path(env_map["XDG_CONFIG_HOME"]).expanduser()
        else:
            cfg_base = resolved_home / ".config"
        return cfg_base / "opencode" / "skills"

    @staticmethod
    def _build_entry(
        *,
        command: str | None,
        args: list[str] | None,
        env_vars: dict[str, str] | None,
    ) -> dict[str, Any]:
        resolved_cmd, resolved_args = resolve_mcp_command_and_args(command, args)
        cmd_list = [resolved_cmd, *resolved_args]
        entry: dict[str, Any] = {
            "type": "local",
            "command": cmd_list,
        }
        if env_vars:
            entry["environment"] = env_vars
        return entry

    def render_mcp_snippet(
        self,
        *,
        command: str | None = None,
        args: list[str] | None = None,
        server_name: str = "dualai",
        env_vars: dict[str, str] | None = None,
    ) -> str:
        payload = {
            "mcp": {
                "servers": {
                    server_name: self._build_entry(
                        command=command,
                        args=args,
                        env_vars=env_vars,
                    )
                }
            }
        }
        return json.dumps(payload, indent=2)

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        raw = path.read_text(encoding="utf-8-sig").strip()
        if not raw:
            return {}
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DualAIError(
                f"Existing OpenCode config '{path}' is invalid JSON: {exc}",
                code="invalid_existing_config",
            ) from exc
        if not isinstance(loaded, dict):
            raise DualAIError(
                f"Expected JSON object in '{path}'.",
                code="invalid_existing_config",
            )
        return dict(loaded)

    def install(
        self,
        scope: IntegrationScope = "user",
        *,
        command: str | None = None,
        args: list[str] | None = None,
        server_name: str = "dualai",
        env_vars: dict[str, str] | None = None,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
        dry_run: bool = False,
        install_skill: bool = True,
    ) -> IntegrationResult:
        cfg_path = self.resolve_mcp_config_path(
            scope,
            home=home,
            project_dir=project_dir,
            platform_name=platform_name,
            env=env,
        )
        assert cfg_path is not None

        data = self._load_json(cfg_path)
        mcp_section = data.get("mcp")
        if mcp_section is None:
            mcp_section = {}
        elif not isinstance(mcp_section, dict):
            raise DualAIError(
                f"Expected 'mcp' object in '{cfg_path}'.",
                code="invalid_existing_config",
            )

        servers = mcp_section.get("servers")
        if servers is None:
            servers = {}
        elif not isinstance(servers, dict):
            raise DualAIError(
                f"Expected 'mcp.servers' object in '{cfg_path}'.",
                code="invalid_existing_config",
            )

        new_entry = self._build_entry(command=command, args=args, env_vars=env_vars)
        changed = servers.get(server_name) != new_entry
        backup_path: str | None = None

        if changed and not dry_run:
            if cfg_path.exists():
                bak = cfg_path.with_suffix(cfg_path.suffix + ".bak")
                shutil.copy2(cfg_path, bak)
                backup_path = str(bak)
            updated_servers = dict(servers)
            updated_servers[server_name] = new_entry
            updated_mcp = dict(mcp_section)
            updated_mcp["servers"] = updated_servers
            data["mcp"] = updated_mcp
            atomic_write_json(cfg_path, data)

        skill_path = self._maybe_install_skill(
            scope,
            install_skill=install_skill,
            home=home,
            project_dir=project_dir,
            platform_name=platform_name,
            env=env,
            dry_run=dry_run,
        )

        return IntegrationResult(
            agent_id=self.spec.agent_id,
            display_name=self.spec.display_name,
            scope=scope,
            changed=changed or (skill_path is not None),
            dry_run=dry_run,
            config_path=str(cfg_path),
            backup_path=backup_path,
            skill_path=skill_path,
            snippet=self.render_mcp_snippet(
                command=command,
                args=args,
                server_name=server_name,
                env_vars=env_vars,
            ),
            verified=True if not dry_run else self.verify(
                scope,
                server_name=server_name,
                home=home,
                project_dir=project_dir,
                platform_name=platform_name,
                env=env,
            ),
            message=(
                f"{'Dry-run: would configure' if dry_run else 'Configured'} "
                f"{self.spec.display_name} ({scope}) at {cfg_path}"
            ),
        )

    def uninstall(
        self,
        scope: IntegrationScope = "user",
        *,
        server_name: str = "dualai",
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
        dry_run: bool = False,
    ) -> IntegrationResult:
        cfg_path = self.resolve_mcp_config_path(
            scope,
            home=home,
            project_dir=project_dir,
            platform_name=platform_name,
            env=env,
        )
        assert cfg_path is not None
        if not cfg_path.exists():
            return IntegrationResult(
                agent_id=self.spec.agent_id,
                display_name=self.spec.display_name,
                scope=scope,
                changed=False,
                dry_run=dry_run,
                config_path=str(cfg_path),
                verified=False,
                message=f"No config file at {cfg_path}",
            )

        data = self._load_json(cfg_path)
        mcp_section = data.get("mcp")
        servers = mcp_section.get("servers") if isinstance(mcp_section, dict) else None
        if not isinstance(servers, dict) or server_name not in servers:
            return IntegrationResult(
                agent_id=self.spec.agent_id,
                display_name=self.spec.display_name,
                scope=scope,
                changed=False,
                dry_run=dry_run,
                config_path=str(cfg_path),
                verified=False,
                message=f"Entry '{server_name}' not present in {cfg_path}",
            )

        backup_path: str | None = None
        if not dry_run:
            bak = cfg_path.with_suffix(cfg_path.suffix + ".bak")
            shutil.copy2(cfg_path, bak)
            backup_path = str(bak)
            updated_servers = dict(servers)
            del updated_servers[server_name]
            updated_mcp = dict(mcp_section) if isinstance(mcp_section, dict) else {}
            updated_mcp["servers"] = updated_servers
            data["mcp"] = updated_mcp
            atomic_write_json(cfg_path, data)

        return IntegrationResult(
            agent_id=self.spec.agent_id,
            display_name=self.spec.display_name,
            scope=scope,
            changed=True,
            dry_run=dry_run,
            config_path=str(cfg_path),
            backup_path=backup_path,
            verified=False,
            message=f"Removed '{server_name}' from {cfg_path}",
        )

    def verify(
        self,
        scope: IntegrationScope = "user",
        *,
        server_name: str = "dualai",
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> bool:
        cfg_path = self.resolve_mcp_config_path(
            scope,
            home=home,
            project_dir=project_dir,
            platform_name=platform_name,
            env=env,
        )
        if cfg_path is None or not cfg_path.exists():
            return False
        try:
            data = self._load_json(cfg_path)
        except DualAIError:
            return False
        mcp_section = data.get("mcp")
        if not isinstance(mcp_section, dict):
            return False
        servers = mcp_section.get("servers")
        if not isinstance(servers, dict):
            return False
        entry = servers.get(server_name)
        if not isinstance(entry, dict):
            return False
        cmd = entry.get("command")
        return (isinstance(cmd, list) and len(cmd) > 0) or isinstance(entry.get("url"), str)
