# DualAI Architecture

## Overview

DualAI decouples **caller interfaces** (MCP, CLI, Python API, file watcher) from **destination agent transports** (headless CLI tools, HTTP APIs, interactive relay mailboxes, optional Playwright browser automation) through a central `DualAIEngine` and a filesystem-backed atomic `StateStore`.

```mermaid
flowchart LR
    Callers["MCP Clients / CLI / Python API / File Watcher"] --> Engine["DualAIEngine (src/dualai/core/engine.py)"]
    Engine --> Store["StateStore (FileLock + Atomic JSON)"]
    Engine --> CLI["CliAgentTransport (opencode, claude, codex, gemini)"]
    Engine --> HTTP["HttpAgentTransport (ollama, OpenAI-compatible REST)"]
    Engine --> Mailbox["MailboxTransport (IDE / Desktop Relay Sessions)"]
    Engine --> Browser["ChatGPTWebTransport (Optional Playwright Extra)"]
```

## Module Responsibilities

| Package | Responsibility | Key Types / Entrypoints |
|---|---|---|
| `dualai.protocol` | Envelope schemas, enums, transition rules, domain errors | `RequestEnvelope`, `ResponseEnvelope`, `AgentRecord`, `ComparisonResult` |
| `dualai.security` | Identifier allowlists, path validation, secret redaction, untrusted output boundaries, POSIX permissions | `sanitize_identifier`, `validate_attachment_path`, `format_untrusted_envelope` |
| `dualai.storage` | Cross-platform advisory file locking and atomic JSON persistence | `StateStore`, `atomic_write_json`, `locked_update_json` |
| `dualai.config` | Platform-aware configuration, data, state, and cache path resolution | `DualAIPaths`, `DualAIConfig`, `resolve_paths` |
| `dualai.transports` | Pluggable target backends and OS browser binary discovery | `AgentTransport`, `CliAgentTransport`, `HttpAgentTransport`, `MailboxTransport`, `ChatGPTWebTransport` |
| `dualai.core` | Agent discovery, routing, sync/async dispatch, multi-agent compare, cancellation, conversations | `DualAIEngine`, `build_prompt_text` |
| `dualai.mcp` | MCP server exposing tools and resources over `stdio`, `streamable-http`, and `sse` | `create_mcp_server`, `run_mcp_server` |
| `dualai.client` | Public synchronous and asynchronous Python APIs | `DualAIClient`, `AsyncDualAIClient` |
| `dualai.cli` | Unified cross-platform CLI and legacy `prompt.md` watcher | `main`, `run_bridge_watcher` |
| `dualai.integrations` | Declarative adapters for external agents and `SKILL.md` installation | `IntegrationRegistry`, `JsonMcpServersAdapter`, `CodexTomlAdapter`, `OpenCodeAdapter`, `ContinueYamlAdapter` |

## Request Lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued: submit()
    queued --> running: Direct transport or relay claim
    queued --> cancelled: cancel_request()
    running --> completed: Valid response saved
    running --> failed: Transport or validation error
    running --> timed_out: Exceeded timeout_seconds
    running --> cancelled: cancel_request()
```

1. **Direct Backends** (`CliAgentTransport`, `HttpAgentTransport`, `ChatGPTWebTransport`, `MockTransport`): Run immediately when `wait=True` or on a background worker thread when `wait=False`.
2. **Relay Mailboxes** (`MailboxTransport`): Interactive IDE or desktop agents (Antigravity, Cursor, Windsurf, Claude Desktop, VS Code Copilot, Cline, Roo Code, Continue) register live sessions via `register_agent_session` / `dualai inbox register`, poll `poll_agent_inbox(claim=True)`, and answer via `submit_agent_response`. If no active session heartbeat exists, synchronous `wait=True` fails fast with `AgentUnavailableError` rather than blocking until timeout.

## Design Boundaries

- **Core Isolation**: `dualai.core` never imports Playwright or agent-specific configuration code. `ChatGPTWebTransport` imports Playwright lazily only inside `execute()` and `authenticate_interactive()`.
- **Stdio Safety**: All diagnostic logs write exclusively to `sys.stderr` (`dualai.utils.logger`) so `stdio` MCP JSON-RPC frames on `stdout` are never corrupted.
- **Zero-Rewrite Extensibility**: Adding a new external agent requires registering an `AgentIntegrationSpec` (or custom `AgentIntegrationAdapter`) in `dualai.integrations.registry` without modifying core routing, MCP tools, or CLI commands.

## Data Flow

1. A caller submits a prompt through the MCP server (`create_mcp_server`), CLI (`dualai`), Python API (`DualAIClient` / `AsyncDualAIClient`), or file watcher.
2. `DualAIEngine` sanitizes agent/request/session identifiers (`sanitize_identifier`), validates attachment paths (`validate_attachment_path`), builds the prompt (`build_prompt_text`), and persists a `queued` `RequestEnvelope` via `StateStore` (`filelock` + atomic `os.replace`).
3. Requests route either directly to an executable/network transport (`CliAgentTransport`, `HttpAgentTransport`, `ChatGPTWebTransport`, `MockTransport`) or to a relay inbox (`MailboxTransport`) claimed by an interactive IDE/desktop agent via `poll_agent_inbox`.
4. Returning text is redacted, wrapped with explicit untrusted-data boundaries (`format_untrusted_envelope`, `untrusted=True`), recorded in a `ResponseEnvelope`, and transitioned atomically to `completed` (or `failed`, `timed_out`, `cancelled`).

## External Services

- **Headless CLI Agents** (`CliAgentTransport`): Local CLI binaries such as `opencode` (with optional `OPENCODE_MODEL`), `claude`, `codex`, and `gemini`, supporting plain markdown, single JSON, and NDJSON output streams.
- **HTTP Model APIs** (`HttpAgentTransport`): Local Ollama instances (`OLLAMA_HOST`, default `http://localhost:11434`, auto-selecting the first installed non-embedding `/api/tags` model when `OLLAMA_MODEL` is unset) and OpenAI-compatible REST endpoints (`OPENAI_BASE_URL`, default `https://api.openai.com/v1`).
- **Interactive IDE / Desktop Agents** (`MailboxTransport`): MCP/inbox relay clients including Antigravity, Cursor, Windsurf, Claude Desktop, VS Code Copilot, Cline, Roo Code, and Continue.
- **Optional Web Automation** (`ChatGPTWebTransport`): Isolated Playwright browser automation kept outside core dependencies (`dualai[browser]`) with persistent local profile storage.

## API and Authentication Boundaries

- **Caller vs. Engine Boundary**: Callers interact strictly through MCP tool/resource schemas, CLI subcommands, or `DualAIClient` / `AsyncDualAIClient` methods; internal storage and transport adapters remain encapsulated.
- **Secret Handling**: API keys are referenced indirectly by environment variable name (`api_key_env`, e.g., `OPENAI_API_KEY`) and never written to JSON state files or repository configs.
- **Filesystem & Trust Isolation**: Configuration, state, and browser profiles reside in OS-standard user directories (`platformdirs`) or project-local `.dualai/` with `0700` directory and `0600` file permissions on POSIX systems. All external agent outputs carry `untrusted=True`.

## Known Architectural Limitations

- **No Automatic GUI Control**: Interactive IDE/desktop agents cannot be driven headlessly without an active relay session; synchronous `wait=True` requests fail fast with `AgentUnavailableError` when no live session heartbeat is registered.
- **Single-Host Coordination**: `StateStore` relies on local OS advisory locking (`filelock`) and atomic `os.replace`, targeting single-machine agent coordination rather than distributed cross-host state.
- **Platform Verification Scope**: Automated lint, strict `mypy`, `pytest` (`test_posix_private_permissions` skipped on non-POSIX Windows), and CLI/MCP smoke checks run across Linux, Windows, and macOS (`Python 3.10` to `3.13`) via `.github/workflows/ci.yml`, whereas interactive desktop IDE and live agent runs were executed locally on Linux (`x86_64`); see [cross-platform.md](cross-platform.md).

## Architecture Decision Records

- [ADR-001: Per-request atomic JSON storage](architecture/decisions/ADR-001-per-request-atomic-json-storage.md)
- [ADR-002: Dual-mode routing and relay mailboxes](architecture/decisions/ADR-002-dual-mode-routing-and-relay-mailboxes.md)
- [ADR-003: Isolated optional browser transport](architecture/decisions/ADR-003-isolated-optional-browser-transport.md)
- [ADR-004: Declarative agent integration adapters](architecture/decisions/ADR-004-declarative-agent-integration-adapters.md)
