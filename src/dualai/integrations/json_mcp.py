"""Reusable parameterized adapter for JSON `mcpServers` hosts."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Mapping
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

PathResolver = Callable[
    [IntegrationScope, Path, Path, str, Mapping[str, str]],
    Path | None,
]


class JsonMcpServersAdapter(AgentIntegrationAdapter):
    """Handles any AI agent using JSON `{ "<root_key>": { "<name>": {...} } }` configs."""

    def __init__(
        self,
        spec: AgentIntegrationSpec,
        *,
        mcp_path_resolver: PathResolver,
        skill_dir_resolver: PathResolver | None = None,
        root_key: str = "mcpServers",
        include_type_stdio: bool = False,
        extra_entry_fields: dict[str, Any] | None = None,
    ) -> None:
        self.spec = spec
        self._mcp_path_resolver = mcp_path_resolver
        self._skill_dir_resolver = skill_dir_resolver
        self._root_key = root_key
        self._include_type_stdio = include_type_stdio
        self._extra_entry_fields = extra_entry_fields or {}

    def resolve_mcp_config_path(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        if scope not in self.spec.supported_scopes:
            return None
        return self._mcp_path_resolver(
            scope,
            self._home(home),
            self._project(project_dir),
            self._platform(platform_name),
            self._env(env),
        )

    def resolve_skill_dir(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        if self._skill_dir_resolver is None or scope not in self.spec.supported_scopes:
            return None
        return self._skill_dir_resolver(
            scope,
            self._home(home),
            self._project(project_dir),
            self._platform(platform_name),
            self._env(env),
        )

    def _build_entry(
        self,
        *,
        command: str | None,
        args: list[str] | None,
        env_vars: dict[str, str] | None,
    ) -> dict[str, Any]:
        resolved_cmd, resolved_args = resolve_mcp_command_and_args(command, args)
        entry: dict[str, Any] = {
            "command": resolved_cmd,
            "args": resolved_args,
        }
        if self._include_type_stdio:
            entry["type"] = "stdio"
        if env_vars:
            entry["env"] = env_vars
        entry.update(self._extra_entry_fields)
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
            self._root_key: {
                server_name: self._build_entry(
                    command=command,
                    args=args,
                    env_vars=env_vars,
                )
            }
        }
        return json.dumps(payload, indent=2)

    @staticmethod
    def _load_existing_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        raw_text = path.read_text(encoding="utf-8-sig").strip()
        if not raw_text:
            return {}
        try:
            loaded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise DualAIError(
                f"Existing configuration '{path}' is invalid JSON; refusing to overwrite: {exc}",
                code="invalid_existing_config",
            ) from exc
        if not isinstance(loaded, dict):
            raise DualAIError(
                f"Expected JSON object in '{path}', found {type(loaded).__name__}.",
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
        if cfg_path is None:
            raise DualAIError(
                f"Integration '{self.spec.agent_id}' does not support scope '{scope}'.",
                code="unsupported_scope",
            )

        data = self._load_existing_json(cfg_path)
        servers = data.get(self._root_key)
        if servers is None:
            servers = {}
        elif not isinstance(servers, dict):
            raise DualAIError(
                f"Expected '{self._root_key}' in '{cfg_path}' to be a JSON object.",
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
            data[self._root_key] = updated_servers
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
        if cfg_path is None:
            raise DualAIError(
                f"Integration '{self.spec.agent_id}' does not support scope '{scope}'.",
                code="unsupported_scope",
            )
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

        data = self._load_existing_json(cfg_path)
        servers = data.get(self._root_key)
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
            data[self._root_key] = updated_servers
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
            data = self._load_existing_json(cfg_path)
        except DualAIError:
            return False
        servers = data.get(self._root_key)
        if not isinstance(servers, dict):
            return False
        entry = servers.get(server_name)
        return isinstance(entry, dict) and bool(entry.get("command") or entry.get("url"))
