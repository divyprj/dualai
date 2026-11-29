# ADR-004: Declarative Agent Integration Adapters and Consolidated Skill

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Each AI coding assistant uses different MCP configuration files, root keys (`mcpServers`, `servers`, `mcp.servers`, `[mcp_servers.*]`, YAML `mcpServers` lists), and skill directories. Earlier DualAI iterations also accumulated three overlapping or unrelated `.agents/skills/` folders (`gpt`, `gptdeep`, `grow`) containing hardcoded Windows paths.

## Problem

Hardcoding per-agent installer code in the core engine or CLI makes adding a new agent brittle, while maintaining duplicated `SKILL.md` files across tools causes instruction drift.

## Options Considered

1. **Separate hardcoded scripts and per-agent skills**: High duplication and maintenance drift.
2. **One generic `mcpServers` JSON writer**: Fails on Codex (TOML), OpenCode (`mcp.servers`), VS Code (`servers`), and Continue (YAML).
3. **Declarative `AgentIntegrationSpec` + format-specific adapter classes + single canonical `skills/dualai/SKILL.md`**: Separates agent path/metadata specs from four reusable format engines.

## Decision

Define `AgentIntegrationAdapter` and `AgentIntegrationSpec` in `src/dualai/integrations/base.py`, implement reusable format handlers (`JsonMcpServersAdapter`, `OpenCodeAdapter`, `CodexTomlAdapter`, `ContinueYamlAdapter`) in `src/dualai/integrations/`, and consolidate all agent instructions into one `agentskills.io`-validated `skills/dualai/SKILL.md` bundled inside the wheel.

## Reasons

- Most new `mcpServers`-based tools require only a new declarative `AgentIntegrationSpec` and path resolver in `registry.py` with no changes to core, MCP, or CLI.
- All config edits create `.bak` backups, parse-validate existing configs before writing, and remove only the `dualai` entry on uninstall.
- Packaging `skills/dualai/SKILL.md` into `dualai/_bundled_skills/` keeps one source of truth in git while working from editable or wheel installs without Windows symlink issues.

## Consequences and Trade-offs

- Format handlers rely on each tool's documented or observed config schema (`opencode v2.4.1` verified locally; others verified via official documentation and test assertions) and must be updated if a third-party client changes its schema.
