# ADR-001: Per-Request Atomic JSON Persistence (`StateStore`)

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

DualAI originally relied on two mutable Markdown files (`bridge/prompt.md` and `bridge/report.md`) watched via polling and hashed with Python's process-salted `hash()`. That design lacked request IDs, status lifecycles, concurrency control, and atomic replacement.

## Problem

Multiple agents and MCP/CLI callers can submit requests, poll relay queues, claim items, and record responses concurrently across Linux, macOS, and Windows. Storage must avoid partial reads, lost updates, race conditions on claimed relay tasks, and platform-specific locking pitfalls.

## Options Considered

1. **Single shared Markdown files (`prompt.md` / `report.md`)**: Fails under concurrency and loses request identity and explicit lifecycle state.
2. **SQLite database in WAL mode**: Strong query indexing, but adds schema migrations, binary inspection friction, and `-wal`/`-shm` locking edge cases across certain network mounts and Windows file handles.
3. **Per-entity JSON files with `filelock` + `os.fsync` + `os.replace`**: Isolated immutable ID files per request/response paired with advisory cross-platform locks on mutable state transitions.

## Decision

Implement `StateStore` (`src/dualai/storage/store.py`) and `atomic.py` (`src/dualai/storage/atomic.py`) using individual JSON files under `<state_dir>/{requests,responses,agents,conversations,idempotency}/`, protected by `filelock.FileLock`, same-directory temporary files, `os.fsync()`, and `os.replace()` with bounded `PermissionError` backoff retries on Windows.

## Reasons

- Human-readable and easily inspectable without database tooling.
- Natural concurrency isolation across independent request IDs.
- Zero schema-migration boilerplate during rapid protocol evolution.
- Explicit `expected_current` CAS-like check inside `locked_update_json` prevents two relay workers from claiming the same queued request.

## Consequences and Trade-offs

- Listing requests scans directory JSON files; if request counts grow into tens of thousands, a periodic purge/archive policy or secondary index would be needed.
- Legacy `bridge/prompt.md` -> `bridge/report.md` workflows remain supported through `dualai watch` using SHA-256 digests and atomic writes.
