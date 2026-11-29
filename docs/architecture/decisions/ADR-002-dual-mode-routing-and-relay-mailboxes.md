# ADR-002: Dual-Mode Transport Routing and Relay Mailboxes

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

AI coding environments differ fundamentally in how they can be invoked. CLI tools (`claude`, `codex`, `gemini`, `opencode`) and local/remote HTTP servers (`ollama`, OpenAI-compatible APIs) can be invoked directly as subprocesses or HTTP requests, whereas GUI IDEs and desktop apps (Antigravity, Cursor, Windsurf, Claude Desktop, VS Code Copilot) cannot be spawned headlessly to answer prompts on demand.

## Problem

Treating every registered agent as continuously available causes callers to hang until timeout when an IDE agent is closed or not polling. Conversely, restricting DualAI to direct CLI/HTTP calls would block IDE-to-IDE collaboration.

## Options Considered

1. **Browser/API-only targets**: Excludes CLI assistants and IDE-to-IDE workflows.
2. **Always-queue everything without availability distinction**: Causes synchronous callers to block on offline IDEs and hide configuration gaps.
3. **Unified `AgentTransport` abstraction with explicit 5-state availability and relay mailboxes**: Separates direct backends (`CliAgentTransport`, `HttpAgentTransport`, `ChatGPTWebTransport`, `MockTransport`) from interactive peer `MailboxTransport` queues.

## Decision

Model every destination behind `AgentTransport` and expose honest `AgentAvailability` states (`registered`, `available`, `connected`, `actively_responsive`, `unavailable`). Synchronous `submit(..., wait=True)` against a `MailboxTransport` fails fast with `AgentUnavailableError` unless an active session heartbeat is present, while `wait=False` queues work for later polling via `poll_agent_inbox` and `submit_agent_response`.

## Reasons

- Accurately reflects real operational constraints across CLI, HTTP, browser, and GUI IDE tools.
- Enables asynchronous and synchronous peer workflows over one unified protocol.
- Prevents false readiness claims when a tool is merely configured on disk.

## Consequences and Trade-offs

- IDE agents acting as *responders* must explicitly register/poll via MCP tools (`register_agent_session`, `poll_agent_inbox`, `submit_agent_response`) or `dualai inbox`.
- Synchronous `compare()` across interactive IDEs succeeds only for agents with active connected sessions.
