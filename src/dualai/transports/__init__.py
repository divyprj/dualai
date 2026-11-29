"""Agent transport backends for DualAI."""

from dualai.transports.base import AgentTransport
from dualai.transports.cli_agent import BUILTIN_CLI_SPECS, CliAgentSpec, CliAgentTransport
from dualai.transports.http_agent import HttpAgentTransport
from dualai.transports.mailbox import MailboxTransport
from dualai.transports.mock import MockTransport

__all__ = [
    "BUILTIN_CLI_SPECS",
    "AgentTransport",
    "CliAgentSpec",
    "CliAgentTransport",
    "HttpAgentTransport",
    "MailboxTransport",
    "MockTransport",
]
