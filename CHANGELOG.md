# Changelog

All notable changes to DualAI are recorded in this file.

## [2.0.0-universal] - Unreleased (main)

Note: [pyproject.toml](pyproject.toml) declares version `2.0.0` on `main`, while the historical `v2.0.0` git tag remains on commit `4d7f219` (legacy bridge) until a new release tag is created.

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
- Consolidated `agentskills.io`-compliant `skills/dualai/SKILL.md`, ADRs under `docs/architecture/decisions/`, governance templates, and GitHub Actions matrix CI for Linux, Windows, and macOS.

### Changed
- Replaced flat `dualai/` package and Windows-only `.bat` scripts with `src/dualai/` layout and `pyproject.toml`.
- Updated `TextCleaner` to strip standalone UI banners only outside fenced code blocks.
- Fixed ChatGPT Web turn-count verification so stale turns cannot be returned as fresh answers.

### Fixed
- Added Ollama `/api/tags` installed-model auto-selection when `OLLAMA_MODEL` is unset and explicit `model_not_installed` error reporting when zero models exist.
- Preserved built-in `CliAgentSpec` defaults (`input_mode`, `name`, `capabilities`) when overriding a built-in CLI tool in `config.json` `providers`, added `OPENCODE_MODEL`, and added NDJSON/ANSI extraction in `CliAgentTransport`.
- Typed `mode` parameters in MCP tools (`send_request`, `compare_agents`) with explicit `RequestMode` `Literal` enums.
- Moved optional `tomli` and `playwright.*` `mypy` ignores into `pyproject.toml` overrides so strict `mypy` passes on Python 3.10 through 3.13, and switched `test_validate_attachment_path_size_and_digest` to `write_bytes` for Windows CRLF compatibility.

### Removed
- Duplicated `chatgpt_browser.py`, standalone `account_manager.py`, `login_chatgpt.py`, Windows `.bat` wrappers, hardcoded personal thread URLs/configs, legacy UPI QR asset (`docs/donate_qr.png`), and unrelated/duplicated `.agents/skills/{gpt,gptdeep,grow}/`.
