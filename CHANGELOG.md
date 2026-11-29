# Changelog

All notable changes to DualAI are recorded in this file.

## [2.0.0-universal] - Unreleased (feat/universal-dualai-2.0)

### Added
- Universal Pydantic v2 communication protocol (`RequestEnvelope`, `ResponseEnvelope`, `AgentRecord`, `ConversationRef`, `ContextItem`, `ComparisonResult`) with explicit lifecycle states (`queued`, `dispatched`, `running`, `completed`, `failed`, `timed_out`, `cancelled`).
- Honest agent availability model distinguishing `registered`, `available`, `connected`, `actively_responsive`, and `unavailable`.
- Advisory file-locked and atomic JSON persistence (`StateStore`) with idempotency keys and atomic single-claim relay mailboxes.
- Security boundary guards: identifier allowlists, path validation, `http`/`https`-only HTTP URLs, secret redaction, POSIX `0700`/`0600` permissions, and untrusted response wrapping.
- Cross-platform `platformdirs` runtime paths (`DUALAI_HOME`, `DUALAI_CONFIG`, `DUALAI_STATE_DIR`, `.dualai/`) and Windows/macOS/Linux Chromium-family browser discovery.
- MCP server (`dualai-mcp` / `dualai mcp`) supporting `stdio`, `streamable-http`, and `sse` transports, 11 tools, and 3 resources.
- Unified cross-platform CLI (`dualai`) covering `agents`, `status`, `ask`, `compare`, `request`, `inbox`, `integrate`, `auth`, `mcp`, `watch`, and `doctor`.
- Pluggable transports: `CliAgentTransport` (`opencode`, `claude`, `codex`, `gemini`), `HttpAgentTransport` (`ollama`, OpenAI-compatible REST), `MailboxTransport` (peer relay), `MockTransport`, and isolated optional `ChatGPTWebTransport` (`dualai[browser]`).
- Declarative integration adapters (`dualai integrate`) for Antigravity, Claude Code, Codex CLI/IDE, Cursor, Gemini CLI, Windsurf, OpenCode, Claude Desktop, VS Code Copilot, GitHub Copilot CLI, Cline, Roo Code, and Continue.
- Consolidated `agentskills.io`-compliant `skills/dualai/SKILL.md` and GitHub Actions matrix CI for Linux, Windows, and macOS.

### Changed
- Replaced flat `dualai/` package and Windows-only `.bat` scripts with `src/dualai/` layout and `pyproject.toml`.
- Updated `TextCleaner` to strip standalone UI banners only outside fenced code blocks.
- Fixed ChatGPT Web turn-count verification so stale turns cannot be returned as fresh answers.

### Removed
- Duplicated `chatgpt_browser.py`, standalone `account_manager.py`, `login_chatgpt.py`, Windows `.bat` wrappers, hardcoded personal thread URLs/configs, and unrelated/duplicated `.agents/skills/{gpt,gptdeep,grow}/`.
