"""Tests for DualAIClient and AsyncDualAIClient public APIs."""

from __future__ import annotations

from pathlib import Path

from dualai.client import AsyncDualAIClient, DualAIClient
from dualai.protocol import RequestMode, RequestStatus
from dualai.transports import MockTransport


def test_sync_client_query_and_compare(tmp_path: Path) -> None:
    with DualAIClient(base_dir=tmp_path, register_defaults=False) as client:
        client.engine.register_transport(MockTransport("chatgpt"))
        client.engine.register_transport(MockTransport("claude"))

        ok, text = client.query("Explain consensus", target="chatgpt", deep_mode=True)
        assert ok is True
        assert text == "[chatgpt] Echo (deep): Explain consensus"

        cmp = client.compare(
            "Review module",
            targets=["chatgpt", "claude"],
            mode=RequestMode.REVIEW,
        )
        assert set(cmp.succeeded) == {"chatgpt", "claude"}


async def test_async_client_send_and_compare(tmp_path: Path) -> None:
    client = AsyncDualAIClient(base_dir=tmp_path, register_defaults=False)
    client.engine.register_transport(MockTransport("alpha"))
    client.engine.register_transport(MockTransport("beta"))

    req, resp = await client.send("Check types", target="alpha", mode=RequestMode.ARCHITECTURE)
    assert req.status == RequestStatus.COMPLETED
    assert resp is not None and "Check types" in resp.content

    cmp = await client.compare("Compare", targets=["alpha", "beta"])
    assert cmp.succeeded == ["alpha", "beta"]
