"""Agent integration adapters for external AI coding tools and IDEs."""

from dualai.integrations.base import (
    AgentIntegrationAdapter,
    AgentIntegrationSpec,
    IntegrationResult,
    IntegrationScope,
    VerificationTier,
    default_mcp_command,
    resolve_mcp_command_and_args,
)
from dualai.integrations.json_mcp import JsonMcpServersAdapter
from dualai.integrations.json_opencode import OpenCodeAdapter
from dualai.integrations.registry import IntegrationRegistry, default_registry
from dualai.integrations.skill_loader import (
    install_skill_to_dir,
    load_skill_markdown,
    validate_skill_markdown,
)
from dualai.integrations.toml_codex import CodexTomlAdapter
from dualai.integrations.yaml_continue import ContinueYamlAdapter

__all__ = [
    "AgentIntegrationAdapter",
    "AgentIntegrationSpec",
    "CodexTomlAdapter",
    "ContinueYamlAdapter",
    "IntegrationRegistry",
    "IntegrationResult",
    "IntegrationScope",
    "JsonMcpServersAdapter",
    "OpenCodeAdapter",
    "VerificationTier",
    "default_mcp_command",
    "default_registry",
    "install_skill_to_dir",
    "load_skill_markdown",
    "resolve_mcp_command_and_args",
    "validate_skill_markdown",
]
