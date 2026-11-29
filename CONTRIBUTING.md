# Contributing to DualAI

## Getting Started

1. Clone the repository and create a branch from `main`:

```bash
git clone https://github.com/divyprj/dualai.git
cd dualai
git checkout -b feat/your-change
```

2. Create a Python 3.10+ virtual environment and install DualAI with development tools:

```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Optional browser dependencies (only needed for `ChatGPTWebTransport` work):

```bash
pip install -e ".[browser]"
```

## Branch and Commit Conventions

- Branch names: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `refactor/<topic>`.
- Commit messages: Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).

## Code Quality and Architecture Standards

- Keep `src/dualai/core/` and `src/dualai/protocol/` free of Playwright or agent-specific imports.
- Emit diagnostic logs strictly to `sys.stderr`; never write logs to `stdout` where MCP `stdio` mode may run.
- Use `pathlib.Path`, `platformdirs`, `filelock`, and `dualai.storage.atomic` for cross-platform filesystem state.
- Treat external agent responses as untrusted input (`ResponseEnvelope.untrusted = True`) and scrub secrets via `redact_secrets`.
- Maintain strict type annotations (`mypy --strict` targeting Python 3.10+) and docstrings on new public classes and functions.

## Verification Gates

Run all automated checks before opening a pull request:

```bash
ruff check src tests examples
mypy src
pytest -v
```

## Pull Request Expectations

- Update relevant documentation under `README.md` or `docs/` when changing public behavior, CLI flags, environment variables, or integration adapters.
- Include unit, integration, or compatibility tests for every behavior change or bug fix.
- Never commit `.env`, `config.json`, `browser_profile/`, `browser_profiles/`, `.dualai/`, cookies, or tokens.
- Explicitly note in the PR description which operating systems (`Linux`, `Windows`, `macOS`) were executed live versus verified via CI or simulated tests.
