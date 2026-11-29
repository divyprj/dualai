"""Stderr-safe, secret-redacting logging utilities for DualAI."""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone

from dualai.security.guard import redact_secrets


def get_logger(name: str = "dualai") -> logging.Logger:
    """Return a logger configured to emit safely to stderr without polluting MCP stdout."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(name)s: %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


class Logger:
    """Compatibility console logger writing exclusively to stderr with secret redaction."""

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    @classmethod
    def _emit(cls, level: str, message: str) -> None:
        safe_message = redact_secrets(message)
        print(f"[{cls._timestamp()}] [{level}] {safe_message}", file=sys.stderr, flush=True)

    @classmethod
    def info(cls, message: str) -> None:
        cls._emit("INFO", message)

    @classmethod
    def success(cls, message: str) -> None:
        cls._emit("SUCCESS", message)

    @classmethod
    def warn(cls, message: str) -> None:
        cls._emit("WARN", message)

    @classmethod
    def error(cls, message: str) -> None:
        cls._emit("ERROR", message)

    @classmethod
    def deep(cls, message: str) -> None:
        cls._emit("DEEP", message)
