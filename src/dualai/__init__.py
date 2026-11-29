"""DualAI — Universal, cross-platform AI-to-AI communication and coordination layer."""

from __future__ import annotations

from dualai.core.engine import DualAIEngine
from dualai.protocol.models import (
    AgentAvailability,
    AgentKind,
    AgentRecord,
    ComparisonResult,
    ContextItem,
    RequestEnvelope,
    RequestMode,
    RequestStatus,
    ResponseEnvelope,
)

__version__ = "2.0.0"
__author__ = "Divyansh Prajapati"

__all__ = [
    "AgentAvailability",
    "AgentKind",
    "AgentRecord",
    "ComparisonResult",
    "ContextItem",
    "DualAIEngine",
    "RequestEnvelope",
    "RequestMode",
    "RequestStatus",
    "ResponseEnvelope",
    "__version__",
]
