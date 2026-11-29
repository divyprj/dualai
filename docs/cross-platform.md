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

## Honest Verification Scope

- **Linux (`x86_64`)**: Installed, linted (`ruff`), typechecked (`mypy --strict`), and executed end-to-end (`pytest`, real `mcp` stdio client-server, CLI subprocesses, OpenCode v2.4.1 schema cross-check).
- **Windows & macOS**: Path resolution, browser discovery rules, and adapter config paths for Windows and macOS were tested via simulated OS tests on Linux. **Native Windows and macOS runtime execution has NOT been run in this Linux-only environment**; `.github/workflows/ci.yml` defines a full `ubuntu-latest` / `windows-latest` / `macos-latest` GitHub Actions matrix for automated verification on those operating systems.
