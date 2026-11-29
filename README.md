# DualAI

Universal, cross-platform AI-to-AI communication and coordination layer.

DualAI lets different AI coding assistants, CLI agents, and local/API models discover one another, exchange structured context, delegate work, compare independent outputs, and preserve conversation continuity over one shared MCP, CLI, and Python protocol.

## Key Capabilities

- **Standardized Core Protocol**: Typed Pydantic v2 request/response envelopes (`src/dualai/protocol/models.py`), explicit lifecycle states (`queued`, `dispatched`, `running`, `completed`, `failed`, `timed_out`, `cancelled`), idempotency keys, and conversation tracking.
- **Honest Agent Discovery**: Distinguishes `registered`, `available`, `connected`, `actively_responsive`, and `unavailable` states rather than assuming configured tools have active sessions.
- **MCP Server (`dualai-mcp` / `dualai mcp`)**: Supports `stdio`, `streamable-http`, and `sse` transports, exposing 11 coordination tools and 3 `dualai://` resources.
- **Unified CLI (`dualai`)**: Manage discovery, single-target queries, multi-agent comparisons, async request tracking, relay mailboxes, legacy `bridge/` watching, diagnostics, and external agent integrations.
- **Python Client (`DualAIClient`, `AsyncDualAIClient`)**: Programmatic sync/async access without requiring Playwright.
- **Pluggable Transports**:
  - Headless CLI backends (`opencode`, `claude`, `codex`, `gemini`) when installed on `PATH`
  - HTTP backends (`ollama`, OpenAI-compatible APIs via env-var credentials)
  - Peer relay mailboxes (`antigravity`, `cursor`, `windsurf`, `claude-desktop`, `vscode-copilot`, `cline`, `roo-code`, `continue`, or custom sessions)
  - Isolated optional Playwright driver for ChatGPT Web (`dualai[browser]`)
- **Declarative Agent Integrations (`dualai integrate`)**: Non-destructively configures MCP entries (creating `.bak` backups and preserving unrelated keys) and installs the consolidated `agentskills.io` skill (`skills/dualai/SKILL.md`).
- **Cross-Platform Design**: Built for Linux, Windows, and macOS using `pathlib`, `platformdirs`, `filelock`, and atomic `os.replace` writes.

## Architecture

```text
dualai/
├── .github/                        # CI matrix, CODEOWNERS, PR and issue templates
├── docs/                           # Architecture, ADRs, protocol, compatibility, cross-platform docs
├── examples/                       # Example config and Python client script
├── skills/dualai/SKILL.md          # Consolidated portable Agent Skill
├── src/dualai/
│   ├── cli/                        # Unified `dualai` CLI and legacy bridge watcher
│   ├── client/                     # `DualAIClient` and `AsyncDualAIClient`
│   ├── config/                     # `platformdirs` paths and `DualAIConfig`
│   ├── core/                       # `DualAIEngine` and prompt builder
│   ├── integrations/               # Extensible adapters (JSON, TOML, YAML, OpenCode, VS Code)
│   ├── mcp/                        # `dualai-mcp` server (stdio / streamable-http / sse)
│   ├── protocol/                   # Envelopes, enums, and domain exceptions
│   ├── security/                   # Path/ID guards, secret redaction, untrusted boundaries
│   ├── storage/                    # `filelock` + atomic JSON `StateStore`
│   ├── transports/                 # CLI, HTTP, Mailbox, Mock, isolated ChatGPT Web
│   └── utils/                      # Stderr logger and markdown-safe `TextCleaner`
├── tests/                          # Unit, integration, and compatibility test suites
└── CONTRIBUTING.md                 # Development setup, checks, and PR guidelines
```

See [docs/architecture.md](docs/architecture.md), [docs/architecture/decisions/](docs/architecture/decisions/), and [docs/protocol.md](docs/protocol.md) for system design and envelope details.

## Prerequisites & Installation

Requires **Python 3.10+**.

### Core Installation (Recommended)

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

```powershell
# Windows (PowerShell)
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Using `uv`:

```bash
uv venv
uv pip install -e ".[dev]"
```

### Optional Browser Backend (ChatGPT Web)

Playwright is optional and isolated from core DualAI:

```bash
pip install -e ".[browser]"
playwright install chromium
dualai auth chatgpt
```

## Quick Start

### 1. Check Environment and Available Agents

```bash
dualai doctor
dualai agents
```

### 2. Connect Your AI Agents via MCP

Preview or install DualAI's MCP entry and `SKILL.md` for supported tools:

```bash
dualai integrate list
dualai integrate show claude-code --scope project
dualai integrate install antigravity --scope user
dualai integrate install cursor --scope project --project-dir /path/to/repo
dualai integrate verify
```

See [docs/compatibility-matrix.md](docs/compatibility-matrix.md) for all supported agents, config files, and limitations.

### 3. Send Requests and Compare Agents

```bash
# Query a CLI or HTTP backend
dualai ask opencode "Review this authentication flow for race conditions" --mode review

# Compare multiple targets concurrently
dualai compare "Propose a cache invalidation strategy" --targets claude,codex

# Queue asynchronously for a connected relay IDE session
dualai ask cursor "Audit src/api.py" --async
dualai request get <request_id>
```

### 4. Run as an MCP Server

```bash
# Default stdio transport (used by IDE/CLI MCP hosts)
dualai mcp
# or
dualai-mcp

# Streamable HTTP transport
dualai mcp --transport streamable-http --host 127.0.0.1 --port 8765
```

### 5. Python API

```python
from dualai.client import DualAIClient
from dualai.protocol import RequestMode

with DualAIClient() as client:
    agents = client.list_agents(only_available=True)
    ok, response = client.query(
        "Review this distributed lock implementation",
        target="claude",
        mode=RequestMode.REVIEW,
    )
```

## Configuration

DualAI stores configuration and state outside the repository in OS-standard directories (`platformdirs`), with overrides via a project-local `.dualai/` directory or environment variables. See [examples/config.example.json](examples/config.example.json).

### Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `DUALAI_HOME` | Unset (`.dualai/` or `platformdirs`) | Override the root directory for config, data, state (`state/`), and cache (`cache/`). |
| `DUALAI_STATE_DIR` | `<data/home>/state` | Override runtime state storage (`requests/`, `responses/`, `agents/`, `conversations/`, `logs/`). |
| `DUALAI_CONFIG` | `<config_dir>/config.json` | Override the configuration JSON file path. |
| `DUALAI_ENABLE_MOCK` | Unset | Set to `1` to enable the built-in `mock` echo transport for offline testing. |
| `OLLAMA_HOST` | `http://localhost:11434` | Base URL for the auto-registered `ollama` HTTP transport. |
| `OLLAMA_MODEL` | `llama3.2` | Default model identifier for the `ollama` HTTP transport. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Base URL for the auto-registered `openai-api` OpenAI-compatible HTTP transport. |
| `OPENAI_MODEL` | `gpt-4.1` | Default model identifier for the `openai-api` HTTP transport. |
| `OPENAI_API_KEY` | Unset | Bearer token read dynamically via `api_key_env` for `openai-api` requests. |

## Security

- External agent responses carry `untrusted=True` and are wrapped with explicit untrusted-data boundaries.
- API keys are referenced by environment variable name (`api_key_env`), never committed in config files.
- On POSIX systems, state/profile directories use `0700` permissions and sensitive files use `0600`.
- See [SECURITY.md](SECURITY.md) for full details.

## Known Limitations

- Interactive IDE/desktop relay agents require a live session heartbeat registered over MCP or `dualai inbox`; calling synchronous `ask(wait=True)` with no active session fails fast with `AgentUnavailableError`.
- Live end-to-end tests in the development environment run on Linux (`x86_64`), while Windows and macOS behavior currently relies on cross-platform compatibility simulations and the [GitHub Actions CI matrix](.github/workflows/ci.yml). See [docs/cross-platform.md](docs/cross-platform.md).

## Development & Verification

```bash
ruff check src tests examples
mypy src
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for development conventions and pull request requirements, and [docs/cross-platform.md](docs/cross-platform.md) for Linux, Windows, and macOS verification details.

## Sponsor & License

Created by **Divyansh Prajapati**. Licensed under the [MIT License](LICENSE).

<details>
<summary>Sponsor via UPI (optional)</summary>

| Field | Details |
| :--- | :--- |
| **Recipient** | Divyansh Prajapati |
| **UPI ID** | `surajdivyansh104-1@oksbi` |

<p align="center">
  <img src="docs/donate_qr.png" alt="UPI QR Code" width="180" />
</p>

</details>
