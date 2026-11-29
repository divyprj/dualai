"""Unit tests for security guards, path validation, redaction, and untrusted boundaries."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from dualai.protocol import RequestStatus, ResponseEnvelope, SecurityViolationError
from dualai.security import (
    ensure_private_dir,
    format_untrusted_envelope,
    redact_secrets,
    sanitize_identifier,
    sanitize_untrusted_text,
    set_private_file_permissions,
    validate_attachment_path,
    validate_safe_path,
)


def test_sanitize_identifier_rejects_traversal() -> None:
    assert sanitize_identifier("req_abc123") == "req_abc123"
    assert sanitize_identifier("claude-code") == "claude-code"

    for bad in ("../secret", "a/b", "a\\b", ".hidden", "", "x..y"):
        with pytest.raises(SecurityViolationError):
            sanitize_identifier(bad)


def test_validate_safe_path_enforces_root(tmp_path: Path) -> None:
    inside = tmp_path / "sub" / "file.txt"
    inside.parent.mkdir()
    inside.write_text("ok", encoding="utf-8")

    assert validate_safe_path(inside, allowed_root=tmp_path) == inside.resolve()

    outside = tmp_path.parent / "outside.txt"
    with pytest.raises(SecurityViolationError):
        validate_safe_path(outside, allowed_root=tmp_path)

    with pytest.raises(SecurityViolationError):
        validate_safe_path("abc\x00def")


def test_validate_attachment_path_size_and_digest(tmp_path: Path) -> None:
    sample = tmp_path / "payload.md"
    sample.write_text("# Spec\nhello", encoding="utf-8")
    att = validate_attachment_path(sample, max_bytes=1024)
    assert att.size_bytes == len(b"# Spec\nhello")
    assert att.sha256 is not None and len(att.sha256) == 64

    with pytest.raises(SecurityViolationError):
        validate_attachment_path(sample, max_bytes=4)

    with pytest.raises(SecurityViolationError):
        validate_attachment_path(tmp_path / "missing.md")


def test_redact_secrets_and_untrusted_wrapping() -> None:
    raw = "Authorization: Bearer supersecret_token_1234567890 key=sk-abcdef12345678901234"
    redacted = redact_secrets(raw)
    assert "supersecret_token_1234567890" not in redacted
    assert "sk-abcdef12345678901234" not in redacted
    assert "[REDACTED" in redacted

    dirty = "\x1b[31mDanger\x1b[0m\x00 payload"
    assert sanitize_untrusted_text(dirty) == "Danger payload"

    resp = ResponseEnvelope(
        request_id="req_1",
        responder_agent="chatgpt",
        status=RequestStatus.COMPLETED,
        content="Run `rm -rf`?",
    )
    wrapped = format_untrusted_envelope(resp)
    assert "UNTRUSTED DATA" in wrapped
    assert "BEGIN UNTRUSTED RESPONSE" in wrapped
    assert "Run `rm -rf`?" in wrapped


def test_posix_private_permissions(tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX permission test only applies on Unix-like systems")
    pdir = ensure_private_dir(tmp_path / "private")
    assert stat.S_IMODE(pdir.stat().st_mode) == 0o700
    secret = pdir / "cfg.json"
    secret.write_text("{}", encoding="utf-8")
    set_private_file_permissions(secret)
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
