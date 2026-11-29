"""YAML configuration adapter for Continue (`~/.continue/config.yaml` & `.continue/mcpServers/`)."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from dualai.integrations.base import (
    AgentIntegrationAdapter,
    AgentIntegrationSpec,
    IntegrationResult,
    IntegrationScope,
    resolve_mcp_command_and_args,
)
from dualai.protocol.errors import DualAIError
from dualai.storage.atomic import atomic_write_text


class ContinueYamlAdapter(AgentIntegrationAdapter):
    """Manages Continue's YAML MCP server entries in user config.yaml or project mcpServers."""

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
            return self._project(project_dir) / ".continue" / "mcpServers" / "dualai.yaml"
        return self._home(home) / ".continue" / "config.yaml"

    @staticmethod
    def _build_entry(
        *,
        command: str | None,
        args: list[str] | None,
        server_name: str,
        env_vars: dict[str, str] | None,
    ) -> dict[str, Any]:
        resolved_cmd, resolved_args = resolve_mcp_command_and_args(command, args)
        entry: dict[str, Any] = {
            "name": server_name,
            "command": resolved_cmd,
            "args": resolved_args,
        }
        if env_vars:
            entry["env"] = env_vars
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
            "name": "DualAI MCP Server",
            "version": "2.0.0",
            "schema": "v1",
            "mcpServers": [
                self._build_entry(
                    command=command,
                    args=args,
                    server_name=server_name,
                    env_vars=env_vars,
                )
            ],
        }
        return yaml.safe_dump(payload, sort_keys=False).strip()

    @staticmethod
    def _load_yaml(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        raw = path.read_text(encoding="utf-8-sig").strip()
        if not raw:
            return {}
        try:
            loaded = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise DualAIError(
                f"Existing Continue YAML '{path}' is invalid: {exc}",
                code="invalid_existing_config",
            ) from exc
        if loaded is None:
            return {}
        if not isinstance(loaded, dict):
            raise DualAIError(
                f"Expected YAML mapping in '{path}', found {type(loaded).__name__}.",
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

        data = self._load_yaml(cfg_path)
        if not data and scope == "project":
            data = {"name": "DualAI MCP Server", "version": "2.0.0", "schema": "v1"}
        elif not data and scope == "user":
            data = {"name": "Continue Config", "version": "1.0.0", "schema": "v1"}

        raw_servers = data.get("mcpServers")
        if raw_servers is None:
            servers: list[dict[str, Any]] = []
        elif isinstance(raw_servers, list):
            servers = [dict(item) for item in raw_servers if isinstance(item, dict)]
        else:
            raise DualAIError(
                f"Expected 'mcpServers' list in '{cfg_path}'.",
                code="invalid_existing_config",
            )

        new_entry = self._build_entry(
            command=command,
            args=args,
            server_name=server_name,
            env_vars=env_vars,
        )

        existing_idx = next(
            (idx for idx, item in enumerate(servers) if item.get("name") == server_name),
            None,
        )
        changed = existing_idx is None or servers[existing_idx] != new_entry
        backup_path: str | None = None

        if changed and not dry_run:
            if cfg_path.exists():
                bak = cfg_path.with_suffix(cfg_path.suffix + ".bak")
                shutil.copy2(cfg_path, bak)
                backup_path = str(bak)
            updated_servers = list(servers)
            if existing_idx is not None:
                updated_servers[existing_idx] = new_entry
            else:
                updated_servers.append(new_entry)
            data["mcpServers"] = updated_servers
            atomic_write_text(cfg_path, yaml.safe_dump(data, sort_keys=False))

        return IntegrationResult(
            agent_id=self.spec.agent_id,
            display_name=self.spec.display_name,
            scope=scope,
            changed=changed,
            dry_run=dry_run,
            config_path=str(cfg_path),
            backup_path=backup_path,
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

        data = self._load_yaml(cfg_path)
        raw_servers = data.get("mcpServers")
        if not isinstance(raw_servers, list):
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

        filtered = [
            item
            for item in raw_servers
            if not (isinstance(item, dict) and item.get("name") == server_name)
        ]
        if len(filtered) == len(raw_servers):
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
            data["mcpServers"] = filtered
            atomic_write_text(cfg_path, yaml.safe_dump(data, sort_keys=False))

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
            data = self._load_yaml(cfg_path)
        except DualAIError:
            return False
        raw_servers = data.get("mcpServers")
        if not isinstance(raw_servers, list):
            return False
        return any(
            isinstance(item, dict)
            and item.get("name") == server_name
            and bool(item.get("command") or item.get("url"))
            for item in raw_servers
        )
