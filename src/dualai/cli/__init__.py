"""CLI package for DualAI."""

from __future__ import annotations

from typing import Any

__all__ = ["build_parser", "main"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from dualai.cli import main as cli_main

        return getattr(cli_main, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
