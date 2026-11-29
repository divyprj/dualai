# Security Policy

## Supported Versions

DualAI `2.0.x` on `main` receives active maintenance and security updates. The legacy standalone `bridge/` scripts (`v2.0.0` tag and earlier) are deprecated and no longer maintained.

## Scope and Trust Model

DualAI is a local cross-agent orchestration layer. Its security model relies on the following guarantees:

1. **Untrusted External Responses**: Content returned by any destination agent (`ResponseEnvelope.untrusted = True`) is treated as untrusted data. DualAI wraps responses with explicit untrusted-data boundaries (`format_untrusted_envelope`) and strips ANSI escapes and ASCII control characters before display.
2. **No Automatic Execution**: DualAI never executes shell commands or modifies local files based on instructions contained inside another agent's response.
3. **Credential Hygiene**: Configuration files reference API keys by environment variable name (`api_key_env`) rather than embedding raw tokens. Secret patterns (`sk-`, `ghp_`, `AIza`, `Bearer ...`) are redacted from logs and error messages.
4. **Private Local State**: On POSIX systems, DualAI creates its state, config, and browser profile directories with `0700` permissions and configuration/state JSON files with `0600` permissions. Persistent browser profiles and local configs are excluded in `.gitignore`.
5. **Path and Identifier Guards**: Request, agent, and conversation identifiers are validated against strict `[A-Za-z0-9_.-]` allowlists without `..` traversal. Attachment paths are canonicalized, verified as regular files, and bounded by `max_attachment_bytes`. HTTP transports reject schemes other than `http://` and `https://`.
6. **Subprocess Safety**: Headless CLI agent invocations always pass argument lists with `shell=False`.

## Reporting a Vulnerability

If you discover a security vulnerability in DualAI, please report it privately through GitHub Security Advisories on `https://github.com/divyprj/dualai` rather than opening a public issue with exploit details.

Do not include session cookies, browser profile directories, API keys, or personal tokens in bug reports or pull requests.
