"""DualAI MCP Server package."""

from __future__ import annotations

from typing import Any

__all__ = ["create_mcp_server", "main", "run_mcp_server"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from dualai.mcp import server

        return getattr(server, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
