"""Central registry of DualAI external agent integration adapters."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from dualai.integrations.base import (
    AgentIntegrationAdapter,
    AgentIntegrationSpec,
    IntegrationScope,
)
from dualai.integrations.json_mcp import JsonMcpServersAdapter
from dualai.integrations.json_opencode import OpenCodeAdapter
from dualai.integrations.toml_codex import CodexTomlAdapter
from dualai.integrations.yaml_continue import ContinueYamlAdapter
from dualai.protocol.errors import AgentNotFoundError


def _antigravity_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".agents" / "mcp_config.json"
    modern_dir = home / ".gemini" / "config"
    legacy_file = home / ".gemini" / "antigravity" / "mcp_config.json"
    if (modern_dir / "mcp_config.json").exists() or modern_dir.exists():
        return modern_dir / "mcp_config.json"
    if legacy_file.exists():
        return legacy_file
    return modern_dir / "mcp_config.json"


def _antigravity_skill_dir(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".agents" / "skills"
    modern_dir = home / ".gemini" / "config"
    legacy_skills = home / ".gemini" / "antigravity" / "skills"
    if modern_dir.exists() or not legacy_skills.exists():
        return modern_dir / "skills"
    return legacy_skills


def _claude_code_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".mcp.json"
    return home / ".claude.json"


def _claude_code_skill_dir(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".claude" / "skills"
    return home / ".claude" / "skills"


def _cursor_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".cursor" / "mcp.json"
    return home / ".cursor" / "mcp.json"


def _cursor_skill_dir(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".cursor" / "skills"
    return home / ".cursor" / "skills"


def _gemini_cli_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".gemini" / "settings.json"
    return home / ".gemini" / "settings.json"


def _gemini_cli_skill_dir(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".gemini" / "skills"
    return home / ".gemini" / "skills"


def _windsurf_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path | None:
    if scope == "project":
        return None
    return home / ".codeium" / "windsurf" / "mcp_config.json"


def _windsurf_skill_dir(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".windsurf" / "skills"
    return home / ".codeium" / "windsurf" / "skills"


def _roaming_app_config_dir(
    home: Path,
    platform_name: str,
    env: Mapping[str, str],
    app_folder: str,
) -> Path:
    """Resolve AppData/Roaming (Windows), Application Support (macOS), or XDG config (Linux)."""
    if platform_name.startswith("win"):
        appdata = env.get("APPDATA")
        base = Path(appdata).expanduser() if appdata else home / "AppData" / "Roaming"
        return base / app_folder
    if platform_name in {"darwin", "macos"}:
        return home / "Library" / "Application Support" / app_folder
    xdg = env.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else home / ".config"
    return base / app_folder


def _claude_desktop_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path | None:
    if scope == "project":
        return None
    return (
        _roaming_app_config_dir(home, platform_name, env, "Claude")
        / "claude_desktop_config.json"
    )


def _vscode_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".vscode" / "mcp.json"
    return _roaming_app_config_dir(home, platform_name, env, "Code") / "User" / "mcp.json"


def _copilot_portable_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".mcp.json"
    copilot_home = env.get("COPILOT_HOME")
    base = Path(copilot_home).expanduser() if copilot_home else home / ".copilot"
    return base / "mcp-config.json"


def _cline_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path | None:
    if scope == "project":
        return None
    return (
        _roaming_app_config_dir(home, platform_name, env, "Code")
        / "User"
        / "globalStorage"
        / "saoudrizwan.claude-dev"
        / "settings"
        / "cline_mcp_settings.json"
    )


def _roo_code_mcp_path(
    scope: IntegrationScope,
    home: Path,
    project_dir: Path,
    platform_name: str,
    env: Mapping[str, str],
) -> Path:
    if scope == "project":
        return project_dir / ".roo" / "mcp.json"
    settings_dir = (
        _roaming_app_config_dir(home, platform_name, env, "Code")
        / "User"
        / "globalStorage"
        / "rooveterinaryinc.roo-cline"
        / "settings"
    )
    legacy = settings_dir / "cline_mcp_settings.json"
    modern = settings_dir / "mcp_settings.json"
    if legacy.exists() and not modern.exists():
        return legacy
    return modern


class IntegrationRegistry:
    """Extensible registry mapping agent IDs to declarative integration adapters."""

    def __init__(self) -> None:
        self._adapters: dict[str, AgentIntegrationAdapter] = {}
        self._aliases: dict[str, str] = {}
        self._register_builtins()

    def register(
        self,
        adapter: AgentIntegrationAdapter,
        *,
        aliases: tuple[str, ...] = (),
    ) -> None:
        """Register or replace an integration adapter and optional alias IDs."""
        self._adapters[adapter.spec.agent_id] = adapter
        for alias in aliases:
            self._aliases[alias] = adapter.spec.agent_id

    def get(self, agent_id: str) -> AgentIntegrationAdapter:
        """Look up an integration adapter by `agent_id` or alias."""
        canonical = self._aliases.get(agent_id, agent_id)
        adapter = self._adapters.get(canonical)
        if adapter is None:
            raise AgentNotFoundError(agent_id)
        return adapter

    def list_adapters(self) -> list[AgentIntegrationAdapter]:
        """Return all registered integration adapters sorted by agent_id."""
        return [self._adapters[key] for key in sorted(self._adapters)]

    def _register_builtins(self) -> None:
        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="antigravity",
                    display_name="Google Antigravity",
                    category="ide",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "Cannot be spawned headlessly as a target; collaborates as an "
                        "MCP caller or relay mailbox session.",
                    ),
                    notes=(
                        "Writes mcp_config.json (~/.gemini/config/mcp_config.json or "
                        ".agents/mcp_config.json) and installs portable SKILL.md."
                    ),
                ),
                mcp_path_resolver=_antigravity_mcp_path,
                skill_dir_resolver=_antigravity_skill_dir,
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="claude-code",
                    display_name="Claude Code",
                    category="cli",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=True,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    cli_binary="claude",
                    cli_add_hint=(
                        "claude mcp add --scope user --transport stdio dualai -- "
                        "python -m dualai.mcp.server"
                    ),
                    limitations=(
                        "Headless invocation (`target='claude'`) requires the `claude` CLI "
                        "binary and valid Anthropic authentication.",
                    ),
                    notes=(
                        "Configures ~/.claude.json (user) or .mcp.json (project) and "
                        "installs SKILL.md to ~/.claude/skills or .claude/skills."
                    ),
                ),
                mcp_path_resolver=_claude_code_mcp_path,
                skill_dir_resolver=_claude_code_skill_dir,
                include_type_stdio=True,
            )
        )

        self.register(
            CodexTomlAdapter(
                AgentIntegrationSpec(
                    agent_id="codex",
                    display_name="OpenAI Codex CLI / IDE",
                    category="cli",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=True,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="toml_codex",
                    cli_binary="codex",
                    cli_add_hint="codex mcp add dualai -- python -m dualai.mcp.server",
                    limitations=(
                        "Headless invocation (`target='codex'`) requires the `codex` CLI "
                        "binary and valid OpenAI authentication.",
                    ),
                    notes=(
                        "Writes [mcp_servers.dualai] to ~/.codex/config.toml or "
                        ".codex/config.toml (shared by Codex CLI & IDE) and installs SKILL.md."
                    ),
                )
            ),
            aliases=("codex-cli", "codex-ide"),
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="cursor",
                    display_name="Cursor",
                    category="ide",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "Cannot be invoked headlessly as a CLI target; collaborates as an "
                        "MCP caller or relay mailbox session.",
                    ),
                    notes=(
                        "Configures ~/.cursor/mcp.json or .cursor/mcp.json and installs "
                        "SKILL.md to ~/.cursor/skills or .cursor/skills."
                    ),
                ),
                mcp_path_resolver=_cursor_mcp_path,
                skill_dir_resolver=_cursor_skill_dir,
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="gemini-cli",
                    display_name="Gemini CLI",
                    category="cli",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=True,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    cli_binary="gemini",
                    cli_add_hint="gemini mcp add dualai python -m dualai.mcp.server",
                    limitations=(
                        "Headless invocation (`target='gemini'`) requires the `gemini` CLI "
                        "binary and valid Google/Gemini CLI credentials.",
                    ),
                    notes=(
                        "Configures ~/.gemini/settings.json or .gemini/settings.json and "
                        "installs SKILL.md to ~/.gemini/skills or .gemini/skills."
                    ),
                ),
                mcp_path_resolver=_gemini_cli_mcp_path,
                skill_dir_resolver=_gemini_cli_skill_dir,
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="windsurf",
                    display_name="Windsurf",
                    category="ide",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=False,
                    supported_scopes=("user",),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "Windsurf MCP uses global ~/.codeium/windsurf/mcp_config.json; "
                        "cannot be invoked headlessly as a CLI target.",
                    ),
                    notes=(
                        "Configures ~/.codeium/windsurf/mcp_config.json and installs "
                        "SKILL.md under ~/.codeium/windsurf/skills."
                    ),
                ),
                mcp_path_resolver=_windsurf_mcp_path,
                skill_dir_resolver=_windsurf_skill_dir,
            )
        )

        self.register(
            OpenCodeAdapter(
                AgentIntegrationSpec(
                    agent_id="opencode",
                    display_name="OpenCode",
                    category="cli",
                    supports_mcp=True,
                    supports_skills=True,
                    supports_cli_invoke=True,
                    supported_scopes=("user", "project"),
                    verification_status="native_verified",
                    config_format="json_opencode",
                    cli_binary="opencode",
                    cli_add_hint="opencode mcp add dualai -- python -m dualai.mcp.server",
                    limitations=(
                        "Headless invocation (`target='opencode'`) requires a configured "
                        "model provider in OpenCode.",
                    ),
                    notes=(
                        "Configures mcp.servers.dualai in ~/.config/opencode/opencode.json or "
                        "./opencode.json and installs SKILL.md to OpenCode skills."
                    ),
                )
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="claude-desktop",
                    display_name="Claude Desktop",
                    category="desktop",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user",),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "Desktop GUI app only; requires app restart after MCP config changes.",
                    ),
                    notes="Configures claude_desktop_config.json on Windows, macOS, and Linux.",
                ),
                mcp_path_resolver=_claude_desktop_mcp_path,
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="vscode-copilot",
                    display_name="VS Code / GitHub Copilot",
                    category="ide",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_vscode_servers",
                    limitations=(
                        "Uses native VS Code `servers` schema (.vscode/mcp.json or "
                        "Code/User/mcp.json).",
                    ),
                    notes="Configures VS Code native MCP `servers` block with type='stdio'.",
                ),
                mcp_path_resolver=_vscode_mcp_path,
                root_key="servers",
                include_type_stdio=True,
            ),
            aliases=("vscode",),
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="github-copilot",
                    display_name="GitHub Copilot Portable CLI",
                    category="cli",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "Portable format uses ~/.copilot/mcp-config.json or project .mcp.json.",
                    ),
                    notes="Configures portable Copilot `mcpServers` JSON.",
                ),
                mcp_path_resolver=_copilot_portable_mcp_path,
            ),
            aliases=("copilot",),
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="cline",
                    display_name="Cline",
                    category="extension",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user",),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=("Stored in VS Code globalStorage for saoudrizwan.claude-dev.",),
                    notes="Configures cline_mcp_settings.json across Windows, macOS, and Linux.",
                ),
                mcp_path_resolver=_cline_mcp_path,
            )
        )

        self.register(
            JsonMcpServersAdapter(
                AgentIntegrationSpec(
                    agent_id="roo-code",
                    display_name="Roo Code",
                    category="extension",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="json_mcp_servers",
                    limitations=(
                        "User config stored in VS Code globalStorage for "
                        "rooveterinaryinc.roo-cline.",
                    ),
                    notes="Configures mcp_settings.json (user) or .roo/mcp.json (project).",
                ),
                mcp_path_resolver=_roo_code_mcp_path,
            )
        )

        self.register(
            ContinueYamlAdapter(
                AgentIntegrationSpec(
                    agent_id="continue",
                    display_name="Continue",
                    category="extension",
                    supports_mcp=True,
                    supports_skills=False,
                    supports_cli_invoke=False,
                    supported_scopes=("user", "project"),
                    verification_status="adapter_verified",
                    config_format="yaml_continue",
                    limitations=("MCP servers in Continue require Agent Mode.",),
                    notes=(
                        "Configures ~/.continue/config.yaml or .continue/mcpServers/dualai.yaml."
                    ),
                )
            )
        )


def default_registry() -> IntegrationRegistry:
    """Create a populated IntegrationRegistry with all built-in adapters."""
    return IntegrationRegistry()
