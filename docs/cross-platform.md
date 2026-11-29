# Cross-Platform Support (Linux, Windows, macOS)

## Platform Standards Implemented

DualAI uses `pathlib.Path` and `platformdirs` (`appauthor=False`) across the codebase:

| Platform | Config / Data Dir | State Dir | Cache Dir |
|---|---|---|---|
| **Linux** | `$XDG_CONFIG_HOME/dualai` (`~/.config/dualai`), `$XDG_DATA_HOME/dualai` (`~/.local/share/dualai`) | `$XDG_STATE_HOME/dualai` (`~/.local/state/dualai`) | `$XDG_CACHE_HOME/dualai` (`~/.cache/dualai`) |
| **macOS** | `~/Library/Application Support/dualai` | `~/Library/Application Support/dualai/state` | `~/Library/Caches/dualai` |
| **Windows** | `%LOCALAPPDATA%\dualai` | `%LOCALAPPDATA%\dualai\state` | `%LOCALAPPDATA%\dualai\Cache` |

Environment overrides `DUALAI_HOME`, `DUALAI_CONFIG`, and `DUALAI_STATE_DIR` work identically across all operating systems, as does project-local `.dualai/` discovery.

## Platform-Specific Engineering Controls

- **File Locking & Atomic Replacement**: `filelock.FileLock` selects `fcntl.flock` on POSIX and `LockFileEx` on Windows. `os.replace()` includes bounded `PermissionError` backoff retries on Windows to mitigate transient antivirus/search-indexer handles.
- **Process Execution**: Subprocess invocations always pass explicit executable/argument arrays (`shell=False`) and read/write UTF-8 safely (`sys.stdout.reconfigure(encoding="utf-8")` on Windows).
- **MCP Invocation Paths**: Integration adapters default to `[sys.executable, "-m", "dualai.mcp.server"]` rather than relying on user `PATH` resolution inside GUI apps on Windows or macOS.
- **Browser Binary Discovery**: `dualai.transports.browser_discovery.discover_browser()` searches OS-standard locations for Brave, Chrome, Edge, and Chromium on Windows (`Program Files`, `Program Files (x86)`, `%LOCALAPPDATA%`), macOS (`/Applications/*.app/Contents/MacOS/*`, `~/Applications/...`), and Linux (`/usr/bin/...`, `/snap/bin/...`, `PATH`).

## Verification Scope

- **Cross-Platform CI (`ubuntu-latest`, `windows-latest`, `macos-latest` across Python `3.10` to `3.13`):** `.github/workflows/ci.yml` executes and passes `ruff check src tests examples`, strict `mypy src`, `pytest -v` (`test_posix_private_permissions` is skipped on non-POSIX Windows), and CLI/MCP entrypoint checks (`dualai --version`, `dualai doctor --json`, `dualai integrate list --json`, `dualai-mcp --help`).
- **Local Runtime Execution (`Linux x86_64`, `Python 3.12.16`):** Live integration tested end-to-end against Google Antigravity (`mcp_config.json` + `SKILL.md` + live MCP relay), OpenCode CLI (`opencode run --format json`), local Ollama (`/api/tags` installed-model auto-selection + live `r1:latest` query), multi-agent `compare`, and `uv build --wheel`.
- **Remaining Manual Desktop Scope:** Native interactive IDE extensions and interactive `dualai auth chatgpt` Playwright browser sessions have not been manually driven on physical Windows or macOS desktops.
