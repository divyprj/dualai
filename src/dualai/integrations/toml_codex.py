"""TOML configuration adapter for OpenAI Codex CLI and Codex IDE."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import tomli_w

from dualai.integrations.base import (
    AgentIntegrationAdapter,
    AgentIntegrationSpec,
    IntegrationResult,
    IntegrationScope,
    resolve_mcp_command_and_args,
)
from dualai.protocol.errors import DualAIError
from dualai.storage.atomic import atomic_write_text

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[import-not-found]


class CodexTomlAdapter(AgentIntegrationAdapter):
    """Manages `[mcp_servers.<name>]` inside `~/.codex/config.toml` or `.codex/config.toml`."""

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
            return self._project(project_dir) / ".codex" / "config.toml"
        return self._home(home) / ".codex" / "config.toml"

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
            return self._project(project_dir) / ".agents" / "skills"
        resolved_home = self._home(home)
        codex_skills = resolved_home / ".codex" / "skills"
        agents_skills = resolved_home / ".agents" / "skills"
        if codex_skills.exists() and not agents_skills.exists():
            return codex_skills
        return agents_skills

    @staticmethod
    def _build_entry(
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
            "mcp_servers": {
                server_name: self._build_entry(
                    command=command,
                    args=args,
                    env_vars=env_vars,
                )
            }
        }
        return tomli_w.dumps(payload).strip()

    @staticmethod
    def _load_toml(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        raw = path.read_text(encoding="utf-8-sig").strip()
        if not raw:
            return {}
        try:
            loaded = tomllib.loads(raw)
        except Exception as exc:
            raise DualAIError(
                f"Existing TOML '{path}' is invalid; refusing to overwrite: {exc}",
                code="invalid_existing_config",
            ) from exc
        if not isinstance(loaded, dict):
            raise DualAIError(
                f"Expected TOML table in '{path}'.",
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

        data = self._load_toml(cfg_path)
        servers = data.get("mcp_servers")
        if servers is None:
            servers = {}
        elif not isinstance(servers, dict):
            raise DualAIError(
                f"Expected [mcp_servers] table in '{cfg_path}'.",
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
            data["mcp_servers"] = updated_servers
            atomic_write_text(cfg_path, tomli_w.dumps(data))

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

        data = self._load_toml(cfg_path)
        servers = data.get("mcp_servers")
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
            data["mcp_servers"] = updated_servers
            atomic_write_text(cfg_path, tomli_w.dumps(data))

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
            data = self._load_toml(cfg_path)
        except DualAIError:
            return False
        servers = data.get("mcp_servers")
        if not isinstance(servers, dict):
            return False
        entry = servers.get(server_name)
        return isinstance(entry, dict) and bool(entry.get("command") or entry.get("url"))
