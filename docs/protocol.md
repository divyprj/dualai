# DualAI Communication Protocol (`v2.0`)

## Envelopes

All communication passes through Pydantic v2 envelopes defined in `src/dualai/protocol/models.py`.

### `RequestEnvelope`

- `schema_version`: `"2.0"`
- `request_id`: `req_<16-hex>` (validated with `[A-Za-z0-9_.-]`, no `..` traversal)
- `source_agent` / `target_agent`: Safe agent identifiers
- `prompt`: Non-whitespace prompt body
- `mode`: `standard | deep | review | architecture | research | debug`
- `context`: List of `ContextItem` (`snippet | file_ref | diff | structured_json | note`)
- `attachments`: Validated `AttachmentRef` entries with SHA-256 and byte size
- `conversation_id`: Persistent `conv_<12-hex>` identifier linked to `ConversationRef`
- `timeout_seconds`: `1..3600` (defaults: `120` standard, `300` deep)
- `status`: `queued | dispatched | running | completed | failed | timed_out | cancelled`
- `idempotency_key`: Optional deduplication key preventing duplicate execution on retries

### `ResponseEnvelope`

- `schema_version`: `"2.0"`
- `request_id`: Correlates 1:1 with `RequestEnvelope`
- `responder_agent`: Agent that fulfilled or failed the request
- `status`: Terminal status (`completed | failed | timed_out | cancelled`)
- `content`: Response text (`markdown | json | text`)
- `conversation_id` / `external_ref`: Preserves external thread or URL continuity
- `artifacts`: List of generated file references (`ArtifactRef`)
- `error`: Structured `ErrorDetail(code, message, retryable, details)` on non-completed outcomes
- `untrusted`: Defaults to `true`; external responses are always treated as untrusted input

## Agent Availability States

| State | Meaning |
|---|---|
| `registered` | Known configuration or built-in slot; no active session or login verified yet |
| `available` | Executable, credentials, or browser session verified ready for on-demand invocation |
| `connected` | Active relay session registered with recent heartbeat |
| `actively_responsive` | Verified live heartbeat or local health probe within `heartbeat_ttl_seconds` |
| `unavailable` | Missing prerequisite (`PATH` binary, API key env var, Playwright, or stale session) |

## Persistence & Concurrency (`StateStore`)

- Each request, response, agent record, and conversation is stored as an individual JSON file under `<state_dir>/{requests,responses,agents,conversations,idempotency}/`.
- Writes use `filelock.FileLock` advisory locks paired with same-directory `tempfile.mkstemp`, `flush()`, `os.fsync()`, and `os.replace()` (with bounded `PermissionError` retries for Windows file indexers).
- Relay workers claim queued work via `claim_next_queued_request()`, which atomically checks `expected_current == RequestStatus.QUEUED` inside `locked_update_json` so concurrent workers cannot claim the same request twice.

## Legacy File Bridge Compatibility

`dualai watch` monitors `bridge/prompt.md` and writes `bridge/report.md` atomically using SHA-256 digest tracking rather than Python's process-salted `hash()`, skipping initial placeholder headers.
