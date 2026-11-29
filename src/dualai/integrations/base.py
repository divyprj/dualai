"""Declarative integration model and base adapter interface for AI agent ecosystems."""

from __future__ import annotations

import os
import shutil
import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from dualai.integrations.skill_loader import install_skill_to_dir

IntegrationScope = Literal["user", "project"]
VerificationTier = Literal[
    "native_verified",
    "adapter_verified",
    "partially_supported",
    "manual_config",
    "unsupported",
    "not_yet_tested",
]


def default_mcp_command() -> tuple[str, list[str]]:
    """Return portable absolute Python executable and module args for GUI/CLI MCP hosts."""
    return sys.executable, ["-m", "dualai.mcp.server"]


def resolve_mcp_command_and_args(
    command: str | None = None,
    args: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Resolve MCP executable and args without attaching `-m` flags to standalone binaries."""
    default_cmd, default_args = default_mcp_command()
    if command is None:
        return default_cmd, list(default_args) if args is None else list(args)
    if args is not None:
        return command, list(args)
    exe_name = Path(command).name.lower()
    if exe_name.startswith("python"):
        return command, list(default_args)
    return command, []


def _default_home(home: Path | None) -> Path:
    return (home or Path.home()).expanduser()


def _default_project(project_dir: Path | None) -> Path:
    return (project_dir or Path.cwd()).expanduser().resolve()


@dataclass(frozen=True)
class AgentIntegrationSpec:
    """Declarative metadata describing how DualAI connects to an external AI agent."""

    agent_id: str
    display_name: str
    category: Literal["ide", "cli", "desktop", "extension"]
    supports_mcp: bool = True
    supports_skills: bool = False
    supports_cli_invoke: bool = False
    supported_scopes: tuple[IntegrationScope, ...] = ("user", "project")
    verification_status: VerificationTier = "adapter_verified"
    config_format: str = "json_mcp_servers"
    limitations: tuple[str, ...] = ()
    notes: str = ""
    cli_binary: str | None = None
    cli_add_hint: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class IntegrationResult(BaseModel):
    """Structured outcome from inspecting, installing, or uninstalling an integration."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    display_name: str
    scope: IntegrationScope
    changed: bool = False
    dry_run: bool = False
    config_path: str | None = None
    backup_path: str | None = None
    skill_path: str | None = None
    snippet: str = ""
    verified: bool = False
    message: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentIntegrationAdapter(ABC):
    """Abstract adapter interface so new agents plug in without modifying core DualAI."""

    spec: AgentIntegrationSpec

    @abstractmethod
    def resolve_mcp_config_path(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        """Resolve the target MCP config file path for `scope` and OS."""

    def resolve_skill_dir(
        self,
        scope: IntegrationScope,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        """Resolve the parent skills directory for `scope` if Agent Skills are supported."""
        return None

    def detect(
        self,
        *,
        home: Path | None = None,
        project_dir: Path | None = None,
        platform_name: str | None = None,
        env: Mapping[str, str] | None = None,
        which_fn: Callable[[str], str | None] = shutil.which,
    ) -> bool:
        """Return True if the external agent or its configuration directory is detected."""
        if self.spec.cli_binary and which_fn(self.spec.cli_binary):
            return True
        resolved_home = self._home(home).resolve()
        for scope in self.spec.supported_scopes:
            cfg = self.resolve_mcp_config_path(
                scope,
                home=home,
                project_dir=project_dir,
                platform_name=platform_name,
                env=env,
            )
            if cfg is not None and (
                cfg.exists()
                or (
                    scope == "user"
                    and cfg.parent.resolve() != resolved_home
                    and cfg.parent.exists()
                )
            ):
                return True
            if scope == "user" and self.spec.supports_skills:
                skill_dir = self.resolve_skill_dir(
                    scope,
                    home=home,
                    project_dir=project_dir,
                    platform_name=platform_name,
                    env=env,
                )
                if (
                    skill_dir is not None
                    and skill_dir.parent.resolve() != resolved_home
                    and skill_dir.parent.exists()
                ):
                    return True
        return False

    @abstractmethod
    def render_mcp_snippet(
        self,
        *,
        command: str | None = None,
        args: list[str] | None = None,
        server_name: str = "dualai",
        env_vars: dict[str, str] | None = None,
    ) -> str:
        """Render human-readable configuration snippet for this agent."""

    @abstractmethod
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
        """Idempotently install DualAI MCP configuration (and optional skill) for this agent."""

    @abstractmethod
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
        """Remove DualAI's MCP entry without touching other user-configured servers."""

    @abstractmethod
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
        """Verify that DualAI is properly configured in the target agent's config file."""

    def _maybe_install_skill(
        self,
        scope: IntegrationScope,
        *,
        install_skill: bool,
        home: Path | None,
        project_dir: Path | None,
        platform_name: str | None,
        env: Mapping[str, str] | None,
        dry_run: bool,
    ) -> str | None:
        if not install_skill or not self.spec.supports_skills:
            return None
        skill_parent = self.resolve_skill_dir(
            scope,
            home=home,
            project_dir=project_dir,
            platform_name=platform_name,
            env=env,
        )
        if skill_parent is None:
            return None
        installed = install_skill_to_dir(skill_parent, dry_run=dry_run)
        return str(installed)

    @staticmethod
    def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
        return os.environ if env is None else env

    @staticmethod
    def _platform(platform_name: str | None) -> str:
        return (platform_name or sys.platform).lower()

    @staticmethod
    def _home(home: Path | None) -> Path:
        return _default_home(home)

    @staticmethod
    def _project(project_dir: Path | None) -> Path:
        return _default_project(project_dir)
