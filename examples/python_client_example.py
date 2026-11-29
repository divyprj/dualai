"""Example Python API usage for DualAI 2.0."""

from __future__ import annotations

from dualai.client import DualAIClient
from dualai.protocol import ContextItem, RequestMode
from dualai.transports import MockTransport


def main() -> None:
    with DualAIClient() as client:
        # Register an in-process mock backend for a zero-dependency local demo.
        client.engine.register_transport(MockTransport("demo-reviewer"))

        agents = client.list_agents()
        print("Known agents:", [f"{a.agent_id}:{a.status.value}" for a in agents])

        ok, response = client.query(
            "Explain two-phase commit trade-offs concisely.",
            target="demo-reviewer",
            mode=RequestMode.ARCHITECTURE,
            context=[
                ContextItem(
                    kind="note",
                    title="Constraint",
                    content="Prefer crash-recovery simplicity over throughput.",
                )
            ],
        )
        print(f"Success={ok}\n{response}")


if __name__ == "__main__":
    main()
