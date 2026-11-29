# ADR-003: Isolated Optional Browser Transport and Stdio Discipline

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

DualAI v2.0 coupled the entire package (`client.py`, `watcher.py`, `chatgpt_browser.py`, `account_manager.py`) directly to Playwright and printed logs to `stdout`. Importing `dualai` without Playwright installed failed, and `stdout` logging breaks JSON-RPC framing in MCP `stdio` servers.

## Problem

DualAI must work as a lightweight core package and `stdio` MCP server across Linux, Windows, and macOS without forcing browser binaries on users who only need CLI, HTTP, or MCP coordination.

## Options Considered

1. **Keep Playwright as a required core dependency**: Bloats installation and breaks minimal server/CLI environments.
2. **Delete ChatGPT Web automation entirely**: Removes existing value for users relying on persistent ChatGPT Web sessions.
3. **Isolate `ChatGPTWebTransport` behind lazy imports (`dualai[browser]`) and route all logs to `sys.stderr`**: Keeps core dependency-light and MCP-safe while preserving and hardening browser automation.

## Decision

Move browser automation exclusively into `src/dualai/transports/chatgpt_web.py` and `src/dualai/transports/browser_discovery.py`, make `playwright>=1.40.0` an optional extra (`[project.optional-dependencies] browser`), and direct all `Logger` and `get_logger` output exclusively to `sys.stderr`.

## Reasons

- Core DualAI, MCP server, CLI, and integration adapters install and test cleanly with zero browser runtime required.
- Enforces HTTPS + ChatGPT host allowlists (`chatgpt.com`, `chat.openai.com`) and new-turn verification inside the isolated browser driver without complicating core protocol code.
- Guarantees `stdio` MCP streams remain uncorrupted by diagnostic output.

## Consequences and Trade-offs

- Users wanting ChatGPT Web automation must install `dualai[browser]` and complete one-time login via `dualai auth chatgpt`.
- DOM selectors in `ChatGPTWebTransport` remain inherently coupled to ChatGPT Web's frontend markup and require periodic verification against live sessions.
